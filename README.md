# Tenute Carnevale

Ricostruzione in Django del sito dell’Azienda Agricola Andrea Carnevale.

## Avvio locale

Con Python 3.12 o compatibile con Django 5.2, esegui `./run-dev.sh`.
Lo script carica `.env` se presente, attiva o crea `.venv`,
aggiorna le dipendenze, applica le migrazioni e avvia Django.
Per usare una virtualenv esistente, imposta `TENUTE_VENV_DIR`.
Puoi passare argomenti a Django, per esempio `./run-dev.sh 127.0.0.1:8001`.

Apri `http://127.0.0.1:8000/`. Il pannello di amministrazione si trova su `/admin/`.
Per creare il primo amministratore, esegui `python manage.py createsuperuser`
in un altro terminale con lo stesso ambiente virtuale e le stesse variabili.
Per popolare un database nuovo con i contenuti del sito, segui la procedura
qui sotto.

## Esportare e ripristinare catalogo e blog

Sul VPS, dalla cartella del progetto, attiva l’ambiente virtuale e carica le
variabili del sito. Se usi un percorso diverso per il file di configurazione
o per la virtualenv, adatta i primi due comandi.

```bash
. .venv/bin/activate
set -a
. ./.env
set +a
```

Nella stessa shell, esporta i prodotti, gli articoli e i modelli
collegati. La fixture conserva traduzioni, fasce di prezzo, schede tecniche,
immagini e relazioni tra prodotti e articoli. Il riferimento all’account autore
viene svuotato per consentire l’importazione senza gli utenti di produzione.
Puoi riassegnare gli autori dopo il caricamento.

```bash
(
  set -euo pipefail
  temp=$(mktemp ./catalogo_blog.XXXXXX)
  trap 'rm -f -- "$temp"' EXIT

  python manage.py dumpdata \
    shop.category shop.product shop.fasciaprezzo shop.paesefasciaprezzo \
    shop.prezzoprodotto shop.immagineprodotto \
    shop.caratteristicaprodotto shop.valorecaratteristicaprodotto \
    blog.topic blog.post blog.postimage \
    --all |
  python -c '
import json
import sys

records = json.load(sys.stdin)
for record in records:
    if record["model"] == "blog.post":
        record["fields"]["author"] = None
json.dump(records, sys.stdout, ensure_ascii=False, indent=2)
print()
' > "$temp"

  mv -- "$temp" catalogo_blog.json
)
```

I campi immagine contengono i percorsi dei file. Archivia a parte le directory
del catalogo e del blog in `MEDIA_ROOT`, che per impostazione predefinita è
`media/`. Se una delle due directory è assente, omettila dal comando.

```bash
tar -czf catalogo_blog_media.tar.gz -C media products blog
```

Copia i due file via SCP o SFTP nel nuovo ambiente. Con Django configurato
per il **nuovo database vuoto**, dalla cartella del progetto esegui:

```bash
python manage.py migrate
mkdir -p media
tar -xzf catalogo_blog_media.tar.gz -C media
python manage.py loaddata ./catalogo_blog.json
python manage.py createsuperuser
```

Carica la fixture prima di iniziare a modificare i contenuti nel nuovo ambiente,
perché `loaddata` può sovrascrivere record con le stesse chiavi primarie. Per
rendere operativo il checkout, configura anche confezioni, spedizioni e
pagamenti.

## Backup completo del VPS

Per conservare anche utenti, ordini e impostazioni, crea un dump PostgreSQL e
un archivio di tutta la cartella `media/`. Sul VPS, dalla cartella del progetto,
sostituisci `tenute_carnevale` con il nome del database se diverso.

```bash
umask 077
stamp=$(date +%F-%H%M)
sudo -u postgres pg_dump -Fc tenute_carnevale > "$HOME/tenute-db-$stamp.dump" &&
  pg_restore -l "$HOME/tenute-db-$stamp.dump" > /dev/null &&
  tar -czf "$HOME/tenute-media-$stamp.tar.gz" media/
```

Scarica i file via SCP o SFTP e conserva una copia fuori dal VPS. Il dump
contiene dati di clienti e ordini. Tieni entrambi gli archivi fuori da Git.

### Backup automatico con cron

`run-backup.sh` usa la configurazione PostgreSQL di `.env` (oppure il file
indicato da `TENUTE_ENV_FILE`) e salva gli archivi in `$HOME/backups`
dell’utente che esegue lo script. Eseguilo dal crontab dell’utente che può
leggere `.env` e `media/` e collegarsi a PostgreSQL. Servono i programmi
`pg_dump`, `pg_restore` e `flock`. Il client PostgreSQL deve essere compatibile
con la versione del server.

Fai una prima esecuzione manuale e misura lo spazio realmente occupato:

```bash
/percorso/tenute-carnevale/run-backup.sh
du -sh "$HOME/backups"
df -h "$HOME"
```

Aggiungi al crontab con `crontab -e`, sostituendo il percorso assoluto:

```cron
15 3 * * * /percorso/tenute-carnevale/run-backup.sh
```

L’ora di avvio dipende dal fuso orario del VPS. I nomi degli archivi e i periodi
di rotazione seguono `Europe/Rome` per impostazione predefinita. Puoi cambiare
questo fuso con `TENUTE_BACKUP_TZ`. Ogni settimana ISO e ogni mese conservano
la prima copia completata del periodo. Le tre fasce condividono lo stesso
file tramite hard link quando si riferiscono allo stesso backup.

I limiti predefiniti sono **7 giornalieri, 4 settimanali, 12 mensili**.
Puoi ridurre i mensili locali a **3**, mantenendo i 12 fuori dal VPS,
impostando `TENUTE_BACKUP_MONTHLY=3` nel crontab o in `.env`. Le altre
variabili sono `TENUTE_BACKUP_DAILY` e `TENUTE_BACKUP_WEEKLY`. Usa `0` per
disattivare la conservazione in una fascia. Se `media/` è altrove, imposta
`TENUTE_BACKUP_MEDIA_DIR` al percorso assoluto.

Puoi controllare i log del cron tramite

```bash
grep CRON /var/log/syslog
```

Dal tuo computer, scarica una singola copia usando il nome restituito da
`ls -t ~/backups/daily` sul VPS:

```bash
scp 'UTENTE@IP_VPS:backups/daily/tenute-AAAA-MM-GG.tar' .
```

Ogni file contiene `database.dump` (formato personalizzato PostgreSQL) e
`media.tar.gz` (contenuto di `MEDIA_ROOT`). Per ispezionarlo senza ripristinare
la produzione:

```bash
tar -tf tenute-AAAA-MM-GG.tar
```

## App

- `accounts` contiene il modello utente basato su `AbstractUser`, amministrato
  tramite `UserAdmin`. Django gestisce hash, validazione password, sessioni,
  gruppi, permessi, cambio e recupero password.
- `shop` contiene categorie, prodotti e carrello. Prezzo, SKU, visibilità e
  disponibilità si impostano direttamente sul prodotto.
- `product_packaging` contiene le confezioni collegate ai prodotti. In admin si
  impostano disponibilità, costo in euro, dimensioni in centimetri e peso in
  chilogrammi, capacità, prodotti compatibili e costo del riempitivo.
- `blog` contiene articoli, bozze, pubblicazione programmata e immagini.
  La data di pubblicazione vuota mantiene l’articolo in bozza.
- `pages` contiene le pagine istituzionali e il modulo di contatto.

## Magazzino

Dalla home dell’admin, apri **Magazzino** per aggiornare in un’unica pagina
le quantità di prodotti e confezioni. La pagina mostra le sezioni per cui
l’utente ha il permesso standard di modifica. Le quantità partono da zero e
si gestiscono separatamente dalla disponibilità commerciale.

## Catalogo, schede e contenuti degli utenti

In admin puoi assegnare più categorie e scegliere prodotti correlati. La
correlazione è reciproca. La miniatura del prodotto compare negli elenchi e
nelle schede dei correlati. Aggiungi e ordina separatamente le foto della
galleria nella scheda prodotto.

Crea le caratteristiche riutilizzabili nello shop o nel blog, poi assegna un
valore a ciascuna caratteristica nella scheda prodotto o articolo. Una stessa
caratteristica può comparire una volta per prodotto o articolo.

Recensioni e commenti sono visibili dopo l'approvazione nell'admin. Le email
sono a uso della moderazione. Il contrassegno «Acquisto verificato» si assegna
dall'admin, in attesa del collegamento agli ordini.

## Listini e tariffe di spedizione

In admin, configura le fasce e associa a ciascuna i suoi paesi. La fascia
predefinita copre i paesi validi senza associazione. Un paese sconosciuto o un
prezzo mancante non produce un prezzo per fascia. La fixture usa i prezzi
WooCommerce per il listino **Italia** e configura **Altri** come fascia
predefinita, con importi da compilare. Catalogo e carrello attuali continuano
a usare il campo prezzo del prodotto fino all'integrazione del paese di consegna.

In `product_packaging`, assegna i paesi alle zone di spedizione e inserisci le
tariffe per servizio, zona e soglia massima di peso in chilogrammi. Ogni soglia
è inclusiva. Il campo vuoto identifica la tariffa fissa. Gli importi si
configurano in base al listino del proprio corriere.

## Area account

Il profilo permette di modificare nome ed email e accedere al cambio password
di Django. La rubrica contiene coppie di dati di spedizione e fatturazione
private o aziendali. Il primo indirizzo salvato diventa predefinito.
Nel checkout si può usare un indirizzo della rubrica o salvare i dati
inseriti al momento dell'invio dell'ordine. Lo storico mostra gli ordini
associati all'account, con i dettagli conservati al momento dell'acquisto.

Il link nell’email di benvenuto permette di verificare l’indirizzo e collegare
gli ordini ospite precedenti. Gli utenti già registrati possono richiedere il
link dalla pagina **Informazioni account**. I nuovi ordini ospite vengono
associati all’account che ha verificato l’indirizzo utilizzato al checkout.
Se l’email dell’account cambia, la verifica va ripetuta. Imposta `FULL_URL`
sull’indirizzo pubblico del sito per generare link di verifica utilizzabili.

## Checkout e configurazione

Il carrello conserva gli ID, le quantità e gli ultimi prezzi mostrati nella
sessione Django, identificata dal cookie tecnico `sessionid`. La sessione dura
14 giorni dall'ultimo aggiornamento e sopravvive alla chiusura del browser.
Catalogo, carrello e riepilogo applicano visibilità, disponibilità commerciale
e giacenza correnti. A giacenza zero il prodotto è visibile ma non acquistabile.
Inserisci le quantità effettive in Magazzino dopo aver caricato la fixture.
Quando una quantità è insufficiente, il cliente può ridurla o rimuovere la
riga. I prezzi sono ricalcolati dal database e i cambiamenti sono segnalati.
Il checkout distingue privati e aziende, raccoglie indirizzi internazionali
e propone i servizi attivi per la zona del paese di spedizione. Una tariffa
con soglia di peso vuota è fissa. Il peso di spedizione è la somma dei pesi
dei prodotti e delle confezioni selezionate. Si applica la più piccola
soglia sufficiente, con tariffa fissa di riserva se configurata. Il peso di prodotti e confezioni
è obbligatorio. Un peso di zero è valido.
I supplementi per CAP restano da integrare.

In **Confezionamento → Confezioni** imposta capacità, prodotti compatibili,
costo della scatola, costo del riempitivo per posto libero, peso della scatola
a vuoto e giacenza. Per esempio, una scatola da sei posti può contenere
tre bottiglie di un vino, due di un altro e un posto di riempitivo.
Il carrello sceglie la combinazione compatibile e disponibile che minimizza
il costo totale di scatole e riempitivo. Il costo è incluso nella spedizione.
Se il carrello non si può confezionare, il cliente deve modificare il carrello
prima di procedere. Le confezioni sono scalate insieme ai prodotti
e rientrano a magazzino quando l'ordine viene annullato.

La conferma della tariffa salva un ordine **Ricevuto**, con indirizzi,
righe, prezzi e spedizione copiati come valori. Il listino per paese
non è ancora applicato al subtotale.

In **Impostazioni → Ordini e pagamenti** puoi attivare il bonifico con IBAN
e intestatario e scegliere se accettare automaticamente i nuovi ordini.
In **Impostazioni → Notifiche** configura i destinatari per commenti e
recensioni e per gli avvisi al negozio. Quest’ultimo riceve anche i messaggi
dal modulo Contatti e le richieste dei clienti sui loro ordini. Se manca
il destinatario del negozio, i due moduli mostrano un messaggio di
indisponibilità. Il bonifico parte disattivato e l'accettazione automatica
è la modalità iniziale.

L'email iniziale conferma l'accettazione automatica o la ricezione in attesa
di revisione. Se la revisione è manuale, accetta l'ordine dall'admin prima di
rendere visibili le istruzioni di pagamento. Dopo la verifica dell'accredito,
passa a **In elaborazione**. Al momento della spedizione passa a **Spedito**
e puoi indicare un numero di tracciamento. Ogni azione manuale offre l'invio
facoltativo dell'email. Le notifiche usano il backend email di Django.

Alla conferma della spedizione, la creazione dell'ordine e lo scarico delle
quantità avvengono nella stessa transazione prima del pagamento. Se nel
frattempo prezzo o disponibilità cambiano, il cliente torna al carrello.
La scadenza di una sessione Stripe aperta e non pagata annulla l'ordine
e reintegra le scorte. Per annullare un ordine dall'admin, usa **Annulla
ordine** nella scheda dell'ordine. Lo stato diventa `Deleted` e le quantità
delle righe collegate ai prodotti rientrano a magazzino una sola volta. La
causale è facoltativa e viene inclusa se scegli di inviare l'email.
Se l'ordine ha una sessione Stripe aperta, l'admin chiede prima a Stripe di
chiuderla. Per un pagamento già incassato l'eventuale rimborso si gestisce
separatamente. Eliminare l'ordine dal database lascia invariate le giacenze.
Per gli ordini storici privi del collegamento al prodotto, il reintegro va
gestito manualmente.

Il sito mostra un avviso sui cookie tecnici, con informativa sempre accessibile
dal footer. La chiusura dell'avviso viene ricordata per 180 giorni.

## Configurazione tramite variabili d'ambiente

In locale puoi usare questi valori. Esportali nella shell che avvia Django
oppure inseriscili nel file `EnvironmentFile` del servizio Gunicorn.

```dotenv
ALLOW_LOCAL_HOSTS=True
DEBUG=True
LOG_TYPE=CONSOLE
LOG_LEVEL=INFO
CLOG_LEVEL=INFO
DB_IS_SQLITE=True
DEBUG_DOMAIN=debug.domain.it
CONSOLE_EMAIL=True
FULL_URL=http://127.0.0.1:8000/
```

- **Host e debug.** `ALLOW_LOCAL_HOSTS` aggiunge localhost e gli indirizzi
  loopback. `DEBUG_DOMAIN` aggiunge un host di sviluppo solo con `DEBUG=True`.
  Usa `DJANGO_ALLOWED_HOSTS` per gli host espliciti, separati da virgole.
  In produzione imposta `DEBUG=False`, `DJANGO_SECRET_KEY` e gli host pubblici.
- **Log.** `LOG_TYPE` accetta `CONSOLE` o `FILE`. Con `FILE`, indica il
  percorso scrivibile in `LOG_FILE` (predefinito `debug.log` nella radice).
  `LOG_LEVEL` regola il logging Python/Django e `CLOG_LEVEL` quello salvato
  dall'app Logger. Le eccezioni delle viste riportano modulo, classe e metodo
  ricavati dallo stack. Le risposte HTTP 4xx sono registrate come avvisi e le
  5xx come errori. Il registro conserva la route parametrica e il traceback
  completo, incluso il testo dell’eccezione, senza acquisire le variabili
  locali o copiare i dati della richiesta. In Impostazioni → Notifiche puoi
  impostare un indirizzo e il livello minimo per ricevere un link al log
  in Django Admin.
- **Database.** `DB_IS_SQLITE=True` usa il file locale `db.sqlite3`.
  Con `False` Django usa PostgreSQL e legge `DB_NAME`, `DB_USER`,
  `DB_PASSWORD`, `DB_HOST` e `DB_PORT`.
- **Email.** `CONSOLE_EMAIL=True` scrive le email in console. Con `False`,
  configura SMTP usando `DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_PORT`,
  `DJANGO_EMAIL_USER`, `DJANGO_EMAIL_PASSWORD`, `DJANGO_EMAIL_TLS`,
  `DJANGO_EMAIL_SSL` (TLS implicito sulla porta 465),
  `DJANGO_FROM_EMAIL` e `DJANGO_CONTACT_EMAIL`. Se assente, `CONSOLE_EMAIL`
  vale `True`. La scelta del backend dipende solo da questa variabile.
- **URL pubblico.** `FULL_URL` è l'origine del sito. Stripe la usa per il
  ritorno al checkout quando `STRIPE_PUBLIC_BASE_URL` è assente.

`DJANGO_DEBUG` e `DJANGO_DATABASE_LOG_LEVEL` restano
utilizzabili come fallback quando il rispettivo nuovo nome non è impostato.
In produzione il server deve servire gli statici raccolti con `collectstatic`
e conservare separatamente i file caricati in `MEDIA_ROOT`.

## Stripe Checkout

Stripe è disattivato per impostazione predefinita. Installa le dipendenze e
applica le migrazioni con `pip install -r requirements.txt` e
`python manage.py migrate`. Configura i segreti nell'ambiente di Gunicorn:

```sh
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
STRIPE_PUBLIC_BASE_URL=https://shop.example.com
```

Usa come URL di base l'origine del sito, senza percorsi. In locale è ammesso
anche `http://localhost:8000`. Nella Dashboard Stripe, in modalità test,
crea un webhook di tipo snapshot per il tuo account. Imposta come destinazione
`https://shop.example.com/stripe/webhook/` e abilita questi eventi:

- `checkout.session.completed`
- `checkout.session.expired`
- `refund.created`
- `refund.updated`
- `refund.failed`

Poi attiva **Stripe Checkout** in **Shop → Impostazioni ordini e pagamenti**.
Prova con un nuovo ordine accettato: Stripe simula il pagamento su una pagina
ospitata e Django lo conferma solo dopo il webhook. In locale puoi inoltrare
gli eventi con Stripe CLI e usare il segreto stampato dal comando:

```sh
stripe listen --events checkout.session.completed,checkout.session.expired,refund.created,refund.updated,refund.failed --forward-to localhost:8000/stripe/webhook/
```

Per i pagamenti con carta Django riserva le scorte in una bozza per un’ora.
Il webhook `checkout.session.completed` crea l’ordine quando Stripe conferma
il pagamento. Il carrello viene aggiornato alla successiva richiesta del cliente.
`checkout.session.expired` libera le scorte se il pagamento è rimasto incompleto.
Pianifica `run-stripe-reconcile.sh` con il crontab dell’utente che esegue il
sito. Lo script usa `.env` e `.venv`. Per percorsi diversi, imposta
`TENUTE_ENV_FILE` e `TENUTE_VENV_DIR` nel crontab. Eseguilo prima a mano
dalla cartella del progetto con `./run-stripe-reconcile.sh`, poi aggiungi:

```cron
*/15 * * * * /percorso/tenute-carnevale/run-stripe-reconcile.sh
```

Sostituisci il percorso assoluto. La riconciliazione usa l’API di Stripe per
recuperare l’esito di prenotazioni scadute se il webhook manca o se la
creazione della sessione era terminata con un timeout.

Prima di passare dalla sandbox alla modalità live sullo stesso database,
lascia chiudere o annulla i checkout di prova e riconcilia quelli scaduti
con le credenziali di test. Poi usa `STRIPE_SECRET_KEY` della modalità live e
`STRIPE_WEBHOOK_SECRET` della destinazione webhook live.


La sessione resta aperta per un'ora. Quando arriva un pagamento verificato,
l'ordine passa a **In elaborazione** e parte l'email. Se arriva la scadenza
senza incasso, passa ad **Annullato** e i prodotti tornano a magazzino. I
webhook ripetuti non duplicano queste operazioni. Disattivare Stripe nell'admin
impedisce di avviare il pagamento dallo shop e lascia operativi i webhook
per le sessioni già aperte. Gli ordini creati prima di questa integrazione
non hanno una prenotazione tracciata e continuano con il flusso precedente.

Quando avvii un rimborso nella Dashboard Stripe, gli eventi del webhook
aggiornano la sezione **Rimborsi Stripe** nell'ordine Django. Il totale
parziale o completo include soltanto i rimborsi riusciti. I rimborsi restano
separati dallo stato di evasione dell'ordine e dal reintegro a magazzino.
Per un vecchio ordine senza identificativo PaymentIntent, Django usa l'API
Stripe per ritrovare la Checkout Session già associata.

## Lingue e traduzioni

L'italiano rimane la lingua predefinita, con gli URL esistenti. Le pagine in
altre lingue usano i prefissi `/en/`, `/da/` e `/de/`. Il selettore conserva la pagina corrente e i
parametri di ricerca e salva la preferenza in un cookie. Il paese di spedizione è indipendente dalla lingua.

I testi dell'interfaccia e delle pagine istituzionali si trovano nei cataloghi
`locale/<lingua>/LC_MESSAGES/django.po`. Con GNU gettext installato, usa
`python manage.py makemessages -l en -l da -l de` per aggiornare i cataloghi e
`python manage.py compilemessages` per compilarli. Nel pannello admin, il
selettore **Lingua dei contenuti** mostra una lingua alla volta nei campi
traducibili di prodotti, categorie, schede e articoli. Dove manca una
traduzione, il sito mostra il testo italiano. Per le altre lingue i visitatori
possono usare la traduzione integrata nel loro browser, se disponibile.
Per popolare i campi italiani in un database di sviluppo già caricato, esegui
`python manage.py update_translation_fields it` dopo le migrazioni.

## Archivio email e registro errori

Dopo `python manage.py migrate`, le app **Mail** e **Logger** compaiono nell'admin
per gli utenti autorizzati. I messaggi di contatto e le notifiche degli ordini
vengono salvati nell'archivio Mail e inviati tramite il backend Django.
Le email di recupero password usano direttamente Django, così i link di
reimpostazione restano fuori dall'archivio.

Le comunicazioni usano un layout aziendale condiviso e vengono inviate in
HTML e testo semplice. In produzione, imposta `FULL_URL` sul dominio HTTPS
pubblico e pubblica gli statici con `collectstatic`, così il logo PNG e i
collegamenti sono raggiungibili dai destinatari. Puoi controllare i messaggi
archiviati dall'anteprima Mail in Django Admin.

L'admin permette l'anteprima, la duplicazione e l'invio dei messaggi ancora in
coda. Il comando `python manage.py send_mails` ritenta gli invii falliti. Una
mail con invio in corso viene esclusa dal reinvio concorrente. Se un processo
si interrompe durante l'invio, verifica l'esito sul backend prima di sbloccare
il record. In sviluppo, `DJANGO_MAIL_REDIRECT_TO` permette di recapitare le
email archiviate a un indirizzo di prova. Gli allegati sono disponibili solo
nella directory configurata con `DJANGO_MAIL_ATTACHMENTS_ROOT`.

Logger raccoglie gli esiti di invio e le eccezioni delle viste. Registra
metodo e pattern della rotta, escludendo credenziali, cookie, query string e
contenuto dei moduli. Imposta `DJANGO_DATABASE_LOG_LEVEL` per scegliere il
livello minimo (predefinito `INFO`). I file delle campagne del progetto
precedente sono conservati in `mail/legacy/`.

## IP del visitatore e GeoIP locale

Django usa GeoIP2 per ottenere il codice paese ISO a partire da un database
locale. Il middleware espone `request.client_ip` e
`request.client_country_code`. Quando il paese non è rilevabile, il codice è
`None` e il sito rimane accessibile. Il paese stimato può servire per proporre
un listino. Per la conferma dell'ordine occorre usare l'indirizzo di spedizione.

Per simulare un paese nei test, imposta `FORCED_LOCATION=DE` nell'ambiente
oppure `FORCED_LOCATION = "DE"` nella configurazione Django. Sono accettati
codici paese ISO a due lettere. Con valore vuoto o `None`, Django usa GeoIP2.
L'override modifica solo il paese stimato. L'IP rilevato rimane quello reale.

Nell’admin dei log e negli itinerari, il paese e la regione provengono
dall’IP rilevato. `GeoLite2-Country.mmdb` fornisce il paese. Per rilevare anche
la regione, imposta `DJANGO_GEOIP_PATH` sul file `GeoLite2-City.mmdb` e
riavvia Gunicorn. Configura l’aggiornamento dell’edizione City se la usi.
`FORCED_LOCATION` continua a simulare il paese per il negozio.

### Gunicorn e Nginx sullo stesso server

1. Installa le dipendenze con `pip install -r requirements.txt`. Scarica ed
   estrai il file binario **GeoLite2 Country** da MaxMind, oppure **DB-IP Country
   Lite** in formato MMDB. Salvalo in un percorso leggibile dall'utente di
   Gunicorn, fuori dalla directory pubblica e dal repository.
2. Fai ascoltare Gunicorn su `127.0.0.1:8000`, ad esempio con
   `gunicorn --bind 127.0.0.1:8000 config.wsgi:application`. Nel servizio
   Gunicorn imposta queste variabili e riavvialo:

   ```sh
   DJANGO_GEOIP_PATH=/var/lib/geoip/GeoLite2-Country.mmdb
   DJANGO_TRUSTED_PROXY_NETWORKS=127.0.0.1/32
   ```

3. Nel blocco `location` di Nginx che inoltra le richieste a Django, aggiungi
   o aggiorna queste direttive. Mantieni le altre direttive già necessarie
   per TLS, file statici e media:

   ```nginx
   location / {
       proxy_pass http://127.0.0.1:8000;
       proxy_set_header Host $host;
       proxy_set_header X-Real-IP $remote_addr;
       proxy_set_header X-Forwarded-Proto $scheme;
   }
   ```

   `X-Real-IP` viene sovrascritto da Nginx a ogni richiesta. Django lo legge
   solo quando `REMOTE_ADDR` appartiene alle reti fidate; non usa
   `X-Forwarded-For`. Se Nginx e Gunicorn sono su host distinti o in container,
   inserisci nelle reti fidate solo gli indirizzi sorgente effettivi di Nginx
   e limita l'accesso alla porta di Gunicorn a quei proxy. Se davanti a Nginx
   c'è un CDN o un bilanciatore, configura prima il
   [modulo Real IP](https://nginx.org/en/docs/http/ngx_http_realip_module.html)
   con gli indirizzi di quel proxy e con l'header che esso sovrascrive. Questo
   fa sì che `$remote_addr` contenga l'indirizzo del visitatore.
4. Controlla e ricarica Nginx con `sudo nginx -t` e
   `sudo systemctl reload nginx`. Per verificare il file sul server, esegui
   dalla stessa virtualenv e con le stesse variabili di Gunicorn:

   ```sh
   python manage.py shell -c 'from django.contrib.gis.geoip2 import GeoIP2; print(GeoIP2().country_code("8.8.8.8"))'
   ```

Aggiorna il file periodicamente, ad esempio con
[GeoIP Update](https://dev.maxmind.com/geoip/updating-databases/) per MaxMind,
e riavvia i worker Gunicorn dopo la sostituzione. Ogni worker riutilizza il
lettore locale e non invia gli indirizzi IP a un servizio esterno.

#### Redirect da `www` al dominio canonico

Nel blocco HTTPS che inoltra le richieste a Gunicorn, imposta
`server_name tenute-carnevale.it;`. Mantieni le direttive per TLS, statici,
media e proxy in quel blocco. Il blocco dedicato a `www` gestisce il redirect
prima che la richiesta arrivi a Django. In questo schema,
`DJANGO_ALLOWED_HOSTS` deve includere `tenute-carnevale.it`.

Sostituisci il blocco HTTP e aggiungi un blocco HTTPS dedicato a `www`.
Verifica con `sudo certbot certificates` che il certificato copra entrambi
i nomi e adatta i percorsi se Certbot ne riporta altri.

```nginx
server {
    listen 80;
    server_name tenute-carnevale.it www.tenute-carnevale.it;

    return 301 https://tenute-carnevale.it$request_uri;
}

server {
    listen 443 ssl;
    server_name www.tenute-carnevale.it;

    ssl_certificate /etc/letsencrypt/live/tenute-carnevale.it/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tenute-carnevale.it/privkey.pem;
    include /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;

    location / {
        return 301 https://tenute-carnevale.it$request_uri;
    }
}
```

Se il VPS serve anche IPv6, aggiungi `listen [::]:80;` al blocco HTTP e
`listen [::]:443 ssl;` al blocco HTTPS di `www`. Verifica e ricarica Nginx,
poi controlla che entrambi gli URL restituiscano `301` verso
`https://tenute-carnevale.it/blog/?prova=1`.

```bash
sudo nginx -t && sudo systemctl reload nginx
curl -I 'http://www.tenute-carnevale.it/blog/?prova=1'
curl -I 'https://www.tenute-carnevale.it/blog/?prova=1'
```

Se per verificare una proprietà Search Console con `www` usi il file HTML,
aggiungi questa eccezione nel blocco HTTPS di `www`, accanto a `location /`.
Usa il percorso effettivo di `STATIC_ROOT` dopo aver eseguito `collectstatic`.

```nginx
location = /googled9718d6064345d5f.html {
    alias /var/www/django-webapp/tenute-carnevale/staticfiles/site/googled9718d6064345d5f.html;
    default_type text/html;
}
```

Il file di verifica deve rispondere con HTTP `200` sul nome indicato nella
proprietà. La regola di redirect generale va dentro `location /` per dare
precedenza alla corrispondenza esatta del file.

### Aggiornare GeoLite2 con cron

Installa `geoipupdate` e prepara `/etc/GeoIP.conf` con account, chiave MaxMind
e `EditionIDs GeoLite2-Country`. Conserva la chiave nel file di configurazione
leggibile da root. Lo script indica esplicitamente a `geoipupdate` di scrivere
in `/var/lib/geoip`. Gunicorn deve poter leggere il file MMDB da quel percorso.

Sul VPS, dalla cartella del progetto, installa lo script in una directory
gestita da root e prova la prima esecuzione:

```bash
sudo install -o root -g root -m 0755 run-geoip-update.sh /usr/local/sbin/tenute-geoip-update
sudo /usr/local/sbin/tenute-geoip-update
```

La prima esecuzione riuscita riavvia Gunicorn per caricare il database.
In seguito lo script riavvia il servizio solo se i dati sono cambiati rispetto
all’ultima versione caricata. Se il riavvio fallisce, lo ritenta alla prossima
esecuzione. Dopo modifiche allo script nel repository, esegui di nuovo
`sudo install` per aggiornare la copia usata da cron.

Per eseguirlo ogni lunedì alle 04:30 nel fuso del VPS, aggiungi questa riga
con `sudo crontab -e`:

```cron
30 4 * * 1 /usr/local/sbin/tenute-geoip-update
```

Verifica con `systemctl list-timers --all | grep -i geoip` se hai già un timer
che aggiorna lo stesso file e mantieni una sola pianificazione. Per percorsi o
servizi diversi puoi impostare `TENUTE_GEOIP_CONFIG`, `TENUTE_GEOIP_DIR` e
`TENUTE_GUNICORN_SERVICE` nel crontab. Se cambi directory, allinea anche
`DJANGO_GEOIP_PATH` nel servizio Django.

Per usare anche la regione, imposta `EditionIDs GeoLite2-City` in
`/etc/GeoIP.conf`. City fornisce anche il paese. Se vuoi mantenere aggiornati
entrambi i file, usa `EditionIDs GeoLite2-Country GeoLite2-City`. Nel file
di ambiente caricato da Gunicorn imposta:

```dotenv
DJANGO_GEOIP_PATH=/var/lib/geoip/GeoLite2-City.mmdb
```

Reinstalla lo script aggiornato e avvialo con l’edizione City. Il primo
aggiornamento riuscito con City riavvia Gunicorn e carica il nuovo percorso.

```bash
sudo install -o root -g root -m 0755 run-geoip-update.sh /usr/local/sbin/tenute-geoip-update
sudo TENUTE_GEOIP_EDITION=GeoLite2-City /usr/local/sbin/tenute-geoip-update
```

Sostituisci la riga cron esistente con:

```cron
30 4 * * 1 TENUTE_GEOIP_EDITION=GeoLite2-City /usr/local/sbin/tenute-geoip-update
```

### CAP italiani

Dopo le migrazioni, importa il CSV incluso nel repository con:

```bash
python manage.py import_italian_localities
```

Per usare un CSV aggiornato con le stesse colonne, passa il percorso come argomento.
Il comando aggiunge le combinazioni mancanti e può essere rieseguito senza duplicati.

### Preventivi Ecoparcel

Configura `ECOPARCEL_API_TOKEN` nell'ambiente locale o nel file `.env`
ignorato da Git. Da una shell in cui hai già caricato le variabili d'ambiente
e attivato il virtualenv, prova un preventivo per un collo:

```bash
python manage.py ecoparcel_quote IT DE --weight 2 --length 30 --width 20 --height 15
```

Peso in kg, dimensioni esterne in cm. Per un pallet, usa `--package-type pallet`.
Il comando mostra le tariffe del tuo account, con totale, imponibile, IVA e
tempi stimati. Il preventivo usa i paesi e le dimensioni, mentre l'importo
definitivo può dipendere dai CAP. La chiamata è di sola lettura.

#### IVA sulla spedizione

Configura **Aliquota IVA (%)** per ciascun prodotto prima di accettare ordini.
Le aliquote dei prodotti già presenti partono da 0 e vanno verificate.
I prezzi del catalogo sono lordi. Le tariffe manuali del corriere sono
nette e il supplemento carburante si applica al netto. Per Ecoparcel, il
totale si usa come netto quando l'account riceve preventivi senza IVA.
Se Ecoparcel include un'aliquota fornitore uniforme sul totale, configurala
sul servizio per scorporarla prima di applicare le aliquote del carrello.

Il checkout ripartisce il netto del corriere in base all'imponibile dei
prodotti per aliquota, applica l'IVA e mostra il totale lordo. Se il carrello
è interamente gratuito, il riparto si basa sulle quantità. Con l'opzione di
arrotondamento all'euro, ricava dal lordo arrotondato il nuovo imponibile
totale e lo divide usando le proporzioni della merce. Le quote sono poi
riconciliate al centesimo con il lordo addebitato. L'ordine conserva imponibile,
IVA, lordo e aliquota per ciascuna quota. Configura anche l’aliquota IVA di ogni confezione. Il costo netto della scatola
e del riempitivo entra nel riparto della spedizione con quell’aliquota. Il
checkout mostra il confezionamento lordo su una riga separata e l’ordine ne
conserva il dettaglio IVA.

#### Bozze dal checkout

Imposta anche `ECOPARCEL_SHIPPER_DETAILS` con i recapiti del mittente in formato
JSON. Esempio per il file `.env` caricato da Bash con le variabili esportate:

```bash
ECOPARCEL_SHIPPER_DETAILS='{"country":"IT","company":"Esempio SRL","contact_name":"Mario Rossi","address":"Via Esempio 1","city":"Barile","postcode":"85022","phone":"+39000000000","email_address":"spedizioni@example.com"}'
```

Per gestire CAP ordinari e disagiati con lo stesso corriere, associa lo
stesso paese a due **Zone di spedizione**. Nella zona disagiata compila
**CAP inclusi** e in quella ordinaria **CAP esclusi** con lo stesso elenco.
Puoi incollare i codici o importarli da un file di testo UTF-8. Le liste
si applicano a tutti i paesi assegnati alla zona. Se le due liste sono
vuote, la zona copre tutti i CAP dei suoi paesi. Aggiungi le tariffe delle
due zone allo stesso servizio. Se più zone compatibili si sovrappongono,
si prova prima quella con CAP inclusi, poi quella con CAP esclusi e infine
quella senza filtri.

In Django Admin, attiva **Preventivo Ecoparcel** sul servizio e configura
**Prodotti ammessi** e le zone coperte. Lascia vuoto **Formula della tariffa netta in EUR**.
Scegli **Punto di deposito → domicilio** oppure **Domicilio → domicilio**,
il tipo di collo e gli eventuali servizi aggiuntivi. Per i servizi manuali
**Formula della tariffa netta in EUR** resta obbligatoria.

Il checkout invia i dati di spedizione e tutti i colli in una sola bozza.
Ecoparcel richiede CAP, email e telefono del destinatario. L’importo viene
ricontrollato prima di creare l’ordine. Le eventuali alternative manuali
rimangono selezionabili se il preventivo Ecoparcel è indisponibile. Configura
queste tariffe su servizi di altri corrieri per evitare due prezzi per Ecoparcel. Le tratte
che richiedono una dichiarazione doganale non ancora compilata non sono quotate.

Nella scheda dell’ordine trovi il riferimento `TC-WEB-…`. La scelta del punto
di deposito, la conferma, il pagamento e la richiesta di ritiro si gestiscono
dal portale Ecoparcel. Django invia sempre `confirm_and_pay: false`.

Dopo l'apertura della pagina di spedizione, il checkout carica in secondo
piano le bozze per consegna a domicilio e ritiro a un locker. L'origine
configurata sul servizio (domicilio o punto di deposito) vale per entrambe.
L'opzione locker compare quando Ecoparcel restituisce punti compatibili con
la bozza. La mappa OpenStreetMap mostra la posizione del punto quando
Ecoparcel fornisce le coordinate. Il checkout salva la scelta solo dopo aver
ricontrollato punto e prezzo.

Quando Django registra l'ordine, elimina le bozze delle opzioni scartate.
Un ordine Ecoparcel conserva la bozza selezionata. Un ordine con un altro
corriere elimina tutte le sue bozze Ecoparcel. Un errore dell'API lascia
la bozza in coda per un nuovo tentativo.

Sul VPS, pianifica `run-cleanup.sh` ogni ora nel crontab dell’utente che
può leggere la configurazione del sito e accedere al database. Lo script usa
`.env` e `.venv` come il deploy. Per percorsi diversi, imposta
`TENUTE_ENV_FILE` e `TENUTE_VENV_DIR` nel crontab.

```cron
20 * * * * /percorso/tenute-carnevale/run-cleanup.sh
```

Sostituisci il percorso assoluto. Se avevi già pianificato separatamente
`cleanup_ecoparcel_drafts` o `clearsessions`, usa questa sola riga.

`cleanup_ecoparcel_drafts` riprova le eliminazioni rimaste in coda e rimuove
le bozze non associate a un ordine dopo 24 ore di inattività. Django conserva
il codice remoto nel modello `shop.EcoparcelDraft` e collega le bozze al
checkout con un UUID in sessione. Per una creazione con esito incerto per
timeout, puoi cercare il riferimento `TC-WEB-…` nel portale.
`clearsessions` rimuove dal database le sessioni Django già scadute e viene
eseguito anche se la pulizia Ecoparcel fallisce.

Per confrontare il JSON del checkout con il benchmark, imposta temporaneamente
`ECOPARCEL_LOG_ORDER_PAYLOAD=True` nel `.env` locale e riavvia Django.
Con `DEBUG=True` e `LOG_LEVEL=INFO`, il log riporta il corpo esatto di
`POST /api/order/`. Il JSON contiene i recapiti della spedizione. Usa dati
di test e rimuovi l'impostazione dopo la verifica.

#### Benchmark delle bozze

Dalla shell con il virtualenv attivo e `ECOPARCEL_API_TOKEN` esportato,
esegui:

```bash
python manage.py ecoparcel_benchmark /tmp/ecoparcel-scenario.json --samples 3 --parcels 1 2 4
```

Crea il file scenario fuori dal repository, usando indirizzi di test
autorizzati e validi per la tratta. Il comando usa un solo tipo di collo
campione, replicato una, due o quattro volte nella stessa spedizione. Per
riprodurre un checkout con deposito, usa `--transportation-type locker_to_door`
e imposta nello scenario lo stesso paese, CAP e telefono del destinatario.

```json
{
  "shipper_details": {
    "country": "IT", "contact_name": "Mittente test", "address": "Indirizzo mittente",
    "city": "Barile", "postcode": "85022", "phone": "+390972123456", "email_address": "sender@example.com"
  },
  "consignee_details": {
    "country": "DE", "contact_name": "Destinatario test", "address": "Indirizzo destinatario",
    "city": "Berlin", "postcode": "10115", "phone": "+4930123456", "email_address": "receiver@example.com"
  },
  "parcel": {
    "description": "Articoli di cartoleria", "width": 20, "height": 15, "length": 30, "weight": 2, "value": 10
  }
}
```

Per controllare il file localmente puoi aggiungere `--validate-only` al comando.

Il report mostra mediana, 95° percentile e massimo delle richieste
riuscite. Le pause per il limite di frequenza sono escluse dai tempi.
Il test crea bozze sull'account Ecoparcel con pagamento disabilitato e
tenta di eliminarle al termine di ogni prova. In caso di timeout o
pulizia fallita, segnala il riferimento `TC-BENCH-…` da cercare nel portale.
Il checkout non usa questo comando.


## SEO e indicizzazione

In produzione, imposta `FULL_URL=https://tenute-carnevale.it`. Django usa
questo indirizzo per i canonical, gli URL `hreflang` e la sitemap.
`/robots.txt` indica dove si trova la sitemap. Carrello, checkout, account
e ricerca interna espongono `noindex` e restano fuori dalla sitemap.

1. Apri [Google Search Console](https://search.google.com/search-console/)
   e seleziona la proprietà del sito. Se il dominio è rimasto lo stesso
   durante il passaggio da WordPress a Django, puoi usare la proprietà
   esistente.
2. Per una nuova proprietà di tipo **Dominio**, indica `tenute-carnevale.it`
   e aggiungi il record TXT fornito da Google alla zona DNS. La proprietà
   copre anche `www`. Per una proprietà **Prefisso URL** puoi usare il
   file HTML di verifica disponibile a `/googled9718d6064345d5f.html`.
3. In **Sitemap**, invia `https://tenute-carnevale.it/sitemap.xml`.
   Usa **Controllo URL** per verificare home, shop, un prodotto e un articolo.
   Dopo una migrazione, controlla anche qualche vecchio URL per vedere quale
   risposta riceve Google.

### Immagini nel testo del blog

Apri un articolo in Django Admin e aggiungi i file nella sezione
**Immagini nel testo**. Usa **Salva e continua le modifiche** per ottenere
l'URL e il codice HTML da copiare nel punto desiderato del testo, anche nelle
traduzioni. Sostituisci la didascalia e scrivi un testo alternativo nell'attributo
`alt` se la foto trasmette informazioni utili.

```html
<figure class="image-wrap image-right">
  <img src="/media/blog/articles/vigneto.jpg" alt="Filari di Aglianico a Barile">
  <figcaption>I vigneti in autunno.</figcaption>
</figure>
```

- `image-block` interrompe il flusso del testo. Abbinala a `image-left`,
  `image-center` o `image-right` per scegliere l'allineamento.
- `image-wrap image-left` e `image-wrap image-right` fanno scorrere il testo
  accanto alla figura su desktop. Su smartphone la figura resta nel flusso
  della pagina. Per una figura centrata usa `image-block image-center`.

Nel corpo degli articoli, il filtro `blog_article_html` usa il profilo HTML
standard della libreria nh3, che comprende anche tabelle, citazioni,
`details` e `summary`. Le immagini con didascalia usano `figure` e
`figcaption`. Le estensioni al profilo sono in
`pages/templatetags/editorial_text.py`.

### Promozioni e passaparola

In Django Admin, apri **Promozioni** e configura tipo, periodo, prodotti,
sconto e quantità minima. Il minimo somma le unità dei prodotti ammessi.
Lo sconto fisso è per carrello e si ripartisce sulle righe ammesse.
Il checkout applica la migliore promozione automatica, poi un solo coupon
sugli importi dei prodotti ammessi dopo il primo sconto. Gli importi di spedizione e la relativa
IVA vengono calcolati sulla composizione del carrello dopo lo sconto.

Per il passaparola, crea una scheda in **Clienti del passaparola** con il
nome e, se serve, telefono o note. Da una promozione con coupon già salvata
puoi generarne più di uno con **Genera coupon**, indicare un limite di
utilizzi e assegnare il proprietario. Per creare un codice generico
manualmente, usa **Coupon**. Per associare in seguito il cliente a un utente
del sito, scegli l’account dalla scheda del cliente. La scheda del coupon
mostra gli ordini associati, inclusi quelli annullati, che non impegnano
un utilizzo.
