# Tenute Carnevale

Ricostruzione in Django del sito dell’Azienda Agricola Andrea Carnevale.

## Avvio locale

Con Python 3.12 o compatibile con Django 5.2:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py loaddata articoli_wordpress
python manage.py createsuperuser
python manage.py runserver
```

Apri `http://127.0.0.1:8000/`. Il pannello di amministrazione si trova su `/admin/`.
Carica la fixture degli articoli una volta su un database appena creato, prima di
modificarli dal pannello. Contiene il testo e le date dei sette articoli
individuati nell’indice WordPress, con i relativi permalink.

## Catalogo WooCommerce

Per caricare il catalogo iniziale su un database appena migrato:

```sh
mkdir -p media/products
cp shop/fixtures/media/products/*.webp media/products/
python manage.py loaddata prodotti_woocommerce
```

La fixture contiene nove prodotti, le rispettive immagini principali, sei
categorie e una variante per prodotto. Gli SKU assenti nel catalogo pubblico
sono generati come `WC-<id WooCommerce>`. Le varianti esaurite restano visibili
nelle relative schede prodotto come non disponibili. La fixture contiene uno
snapshot dei prezzi e della disponibilità pubblici, senza quantità di magazzino.
Caricala prima di modificare il catalogo dall’admin, poiché `loaddata`
sovrascrive i record con le stesse chiavi primarie.

## App

- `accounts` contiene il modello utente basato su `AbstractUser`, amministrato
  tramite `UserAdmin`. Django gestisce hash, validazione password, sessioni,
  gruppi, permessi, cambio e recupero password.
- `shop` contiene categorie, prodotti, varianti e carrello. In admin crea una
  categoria, poi un prodotto con lo slug WooCommerce e almeno una variante con
  SKU e prezzo. Per un prodotto semplice è sufficiente una variante. Attiva il
  prodotto per renderlo visibile.
- `blog` contiene articoli, bozze, pubblicazione programmata e immagini.
  La data di pubblicazione vuota mantiene l’articolo in bozza.
- `pages` contiene le pagine istituzionali e il modulo di contatto.

## Checkout e configurazione

Il carrello salvato nella sessione rilegge i prezzi e la visibilità delle
varianti dal catalogo. Il checkout mostra il subtotale dei prodotti. La conferma
degli ordini resta disattivata fino alla definizione di pagamento, spedizione e
scorte, incluse le condizioni per prenotare e rilasciare le quantità.

In locale il database è SQLite e le email vengono stampate in console.
Per un ambiente HTTPS configura `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` e
`DJANGO_ALLOWED_HOSTS` (host separati da virgole). Per l’invio effettivo imposta
`DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` e i parametri
`DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_PORT`, `DJANGO_EMAIL_USER`,
`DJANGO_EMAIL_PASSWORD`, `DJANGO_EMAIL_TLS`, `DJANGO_FROM_EMAIL` e
`DJANGO_CONTACT_EMAIL`. Il server di produzione deve servire gli statici
raccolti con `collectstatic` e conservare separatamente i file caricati in
`MEDIA_ROOT`.
