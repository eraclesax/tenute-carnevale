import logging
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Prefetch
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

from shop.models import Product
from shop.shipping_vat import vat_multiplier

from .models import Confezione

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PackedGroup:
    package: Confezione
    quantity: int
    contents: dict[int, int]

    @property
    def empty_slots(self):
        """Restituisce il numero di posti rimasti vuoti nel gruppo di confezioni."""
        return self.quantity * self.package.capacita - sum(self.contents.values())

    @property
    def cost(self):
        """Restituisce il costo del gruppo di confezioni, incluso il riempitivo."""
        return self.package.costo * self.quantity + self.package.costo_riempitivo * self.empty_slots


def cheapest_packing(lines):
    """Calcola i gruppi di confezioni meno costosi IVA inclusa, oppure None se non fattibili."""
    demand = {line["product"].pk: line["quantity"] for line in lines}
    packages = list(
        Confezione.objects.filter(
            disponibile=True, stock_quantity__gt=0, prodotti__in=demand,
        ).distinct().order_by("pk").prefetch_related(Prefetch(
            "prodotti", queryset=Product.objects.filter(pk__in=demand).only("pk").order_by("pk"), to_attr="matching_products",
        ))
    )
    product_rows = {pk: row for row, pk in enumerate(demand)}
    allocations = [(index, product.pk) for index, package in enumerate(packages) for product in package.matching_products]
    if not packages or {pk for _, pk in allocations} != demand.keys():
        return None

    # Decision variables are the number of boxes of each type, then the
    # number of units of each compatible product assigned to each box type.
    box_types = len(packages)
    columns = box_types + len(allocations)
    rows = len(demand) + 2 * box_types
    matrix = lil_matrix((rows, columns))
    minimum = list(demand.values()) + [-float("inf")] * box_types + [0] * box_types
    maximum = list(demand.values()) + [0] * box_types + [float("inf")] * box_types
    unit_total = sum(demand.values())
    cost_scale = unit_total + 1
    objective = []
    multipliers = [vat_multiplier(package.vat_rate) for package in packages]
    upper_bounds = []

    for index, package in enumerate(packages):
        matrix[len(demand) + index, index] = -package.capacita
        matrix[len(demand) + box_types + index, index] = -1
        full_empty_cost = package.costo + package.capacita * package.costo_riempitivo
        # Conserva la precisione del costo lordo e, a parità di costo, preferisce meno scatole.
        objective.append(int(full_empty_cost * multipliers[index] * 1_000_000) * cost_scale + 1)
        upper_bounds.append(min(package.stock_quantity, unit_total))

    for column, (index, product_id) in enumerate(allocations, box_types):
        matrix[product_rows[product_id], column] = 1
        matrix[len(demand) + index, column] = 1
        matrix[len(demand) + box_types + index, column] = 1
        objective.append(-int(packages[index].costo_riempitivo * multipliers[index] * 1_000_000) * cost_scale)
        upper_bounds.append(demand[product_id])

    result = milp(
        c=objective, integrality=[1] * columns, bounds=Bounds(0, upper_bounds),
        constraints=LinearConstraint(matrix.tocsc(), minimum, maximum),
        options={"mip_rel_gap": 0},
    )
    if not result.success:
        if result.status != 2:
            logger.warning("Calcolo confezionamento non riuscito (stato %s).", result.status)
        return None

    counts = [round(value) for value in result.x]
    contents = [{} for _ in packages]
    for column, (index, product_id) in enumerate(allocations, box_types):
        if counts[column]:
            contents[index][product_id] = counts[column]
    return [
        PackedGroup(package, counts[index], contents[index])
        for index, package in enumerate(packages) if counts[index]
    ]


def packing_cost(groups):
    """Somma i costi dei gruppi di confezioni e restituisce il totale come Decimal."""
    return sum((group.cost for group in groups), Decimal("0.00"))
