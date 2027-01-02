# Analisi comunicazione Why Cloud / Android Auto

Analisi statica dell'APK ufficiale **Why Cloud 2.4.0** (`it.onecontrol.and.sicecloud`, `base.apk` estratto da `Why-Cloud_2.4.0_apkcube.apks`) decompilato con `jadx`, con focus su:

1. come l'app comunica via Bluetooth Low Energy con il telecomando;
2. cosa succede esattamente quando da Android Auto si tocca un pulsante virtuale;
3. come la sessione Android Auto mantiene aperta la connessione.

> Nota: i nomi delle classi sono offuscati. Le conclusioni vengono dal grafo delle chiamate e dagli usi dei campi nelle classi chiave elencate in fondo.

## 1. Architettura BLE

Classi principali:

- `it.onecontrol.and.sicecloud.auto.AndroidAutoService` → estende `androidx.car.app.k` (`CarAppService`), entry point Android Auto.
- `N5.b` (`androidx.car.app.y`, `Session`) e `N5.g` (ViewModel della schermata Auto) → costruiscono la griglia dei pulsanti e gestiscono i click.
- `p184z6.f` → gestore periferica richiamato da entrambe le UI (telefono e Auto); estende `it.onecontrol.app.and.core.ble.b`.
- `p065i6.C1347u` → connettore GATT (`BluetoothGatt`), `p065i6.C1336i` → `BluetoothGattCallback`, `p065i6.Q` → coda di scrittura write-with-response.
- `p096m6.c` / `p096m6.b` → cifratura AES e parsing dei pacchetti applicativi.
- `A6.c` → assemblaggio/ricomposizione dei frame TLV e frammentazione.

Caratteristiche e costanti GATT (`M5.b`, `p065i6.F`, `p065i6.N`):

- Service `D973F2E0-B19E-11E2-9E96-0800200C9A66`
- Write characteristic `D973F2E1-B19E-11E2-9E96-0800200C9A66`
- Indication characteristic `D973F2E2-B19E-11E2-9E96-0800200C9A66` (CCCD `00002902` con `ENABLE_INDICATION_VALUE`)
- UUID aggiuntivi `D973F2E3-...` / `D973F2E4-...` per i buffer radio
- `connectGatt(context, autoConnect=false, callback, transport=2)` → connessione **LE diretta**
- Richiesta MTU **247**
- Opzioni tipiche di connessione: `enabledNotification=true`, `maxAttempts=3`, `timeoutMs=15000`, `directConnectFirstAttempt=true`

In `C1333f` dopo la scoperta dei servizi:

- errore service discovery → ritenta (fino a 2 volte, 250 ms);
- se `enabledNotification` → crea la coda `M` e scrive il descrittore di **indication** su `E2`;
- altrimenti se il MTU non è ancora stato negoziato → `requestMtu(247)`;
- all'arrivo dell'MTU (se `enableConnectionPriorityHigh`) viene chiamato `requestConnectionPriority(1)`.

Le notifiche/indication in arrivo su `E2` passano da `C1336i.onCharacteristicChanged` → canale interno (`f13543d`) → parser TLV.

## 2. Protocollo applicativo

### Framing TLV

`p6.a.n` serializza un `p126q6.c`:

```text
byte 0: (type << 4) | seq
byte 1: length
byte 2..: body
```

Per un payload piccolo (`<= 18` byte) si usa un **SimplePacket**:

```text
type = 0x00, seq = 0x00 → header 0x00 0x11
body = 17 byte = [requestId 0x01] + AES-128-ECB/PKCS5(plaintext)
```

Per payload più grande `A6.c` frammenta in `FragmentedPacket` con contatore di frammenti e indice; `p111o6.c` / `A4.n` ricompongono i frame in arrivo.

### Cifratura e risposta

`p096m6.c.y`:

```java
Cipher cipher = Cipher.getInstance("AES/ECB/PKCS5Padding");
cipher.init(ENCRYPT_MODE, new SecretKeySpec(key16, "AES"));
byte[] enc = cipher.doFinal(plaintext);
// payload = [requestId] + enc
```

`p096m6.c.u` in ricezione:

- rifiuta `len == 2` con status `0xCE/0xCD` (pairing), `0xD0` (serve chiave), `0xCF` (non autorizzato);
- decifra con `AES/ECB/PKCS5Padding`;
- verifica `requestId` (`WrongRequestIdException`);
- primo byte del plaintext = **status** (`0` = OK).

### Comandi usati

| Comando | Plaintext | Request ID | Classe |
| --- | --- | --- | --- |
| Premi azione N (0..3) | `[0x01, N]` | `0x01` | `R5.m` (`R5.u`/`R5.m` mode 0) |
| Premi azione N con durata | `[0x04, N, durLo, durHi]` | `0x01` | `R5.m` mode 1 |
| System info | `[0xFF]` | **`0x14`** | `R5.a` case 4 |
| Comando `0x0C` | `[0x0C]` | `0x01` | `R5.a` case 5 |
| Comando `0x06` | `[0x06]` | `0x01` | `R5.f` |
| Richiesta chiave raw | `0x90 0x02` + PIN (32-bit LE) | — (`0x90`) | `R5.d` |

Altri comandi presenti in `R5.a`: `0x5E` (case 0), `0x2F` (1), `0x1B` (2), `0x1C` (3), `0xFF` (4, system info), `0x0C` (5), `0x48` (6), `0x2C` (7), `0x19` (8).

> Nell'app il comando `0x0C` (`[0x0C]`) compare nel flusso di verifica/clonazione (`p037e6.P` ramo `PRESS_ONE_BUTTON`), non in un timer periodico di keepalive. Nell'integrazione Home Assistant è usato come ping cifrato leggero per mantenere attivo il collegamento.

## 3. Cosa succede quando si tocca un pulsante virtuale in Android Auto

La schermata Auto è in `N5.g`: genera una `GridTemplate` con un `GridItem` per ogni `ActionDevice` (numero azione 0..3). Al click:

1. Il listener (`N5.c`, `OnClickDelegateImpl`) imposta `f3802q = new TransmitInfo(number, address)` e invalida la UI.
2. `N5.g.d()` ricostruisce la griglia: l'elemento corrispondente passa in stato loading (`f7007e = true`) e, se non già in corso (`f3803r`), avvia `A.E` ramo `case 20`.
3. `A.E` case 20:
   - chiama `deviceManager.b(address, M5.b.f3528e, new F(0, 127, false), ...)` per **connettersi** e sottoscrivere le indication su `E2` (se già connesso, riusa il GATT esistente);
   - poi chiama `deviceManager.j(new R5.m(actionNumber, null, key, 0), M5.b.a, M5.b.f3525b, 60000L, callback...)`.
4. `R5.m.w()` prepara `[0x01, N]`; `p096m6.c.y()` lo cifra; `A6.c` lo incapsula in TLV `0x00 0x11 ...`.
5. `C1347u.j` → `p065i6.Q` scrive sulla caratteristica `E1` con **write-with-response**.
6. Il telecomando risponde con una **indication su `E2`**: `C1336i.onCharacteristicChanged` → `p111o6.c` → `p096m6.c.u` decifra e verifica `requestId` + status → `R5.m.t` restituisce `true` se status `0`.
7. La callback aggiorna la UI Auto (`N5.g.c()`).

Il timeout del comando è 60 secondi; la connessione viene aperta prima di ogni pressione ma **non viene mai chiusa** al termine.

## 4. Come Android Auto mantiene attiva la connessione

Non c'è un ping periodico nel percorso Android Auto. Il meccanismo è:

- **Processo/sessione viva**: `AndroidAutoService` è un `CarAppService` legato da Android Auto per tutta la durata della sessione in auto; il servizio e il ViewModel della schermata (`N5.g`) restano attivi finché lo schermo/sessione Auto è attiva.
- **Singleton condivisi**: il gestore `p184z6.f` e il connettore `C1347u` sono forniti da Hilt come singleton di processo (stessa istanza usata da app telefono e Auto). `C1347u.f13551l` conserva il riferimento al `BluetoothGatt` aperto.
- **Nessuna disconnessione nel percorso Auto**: dopo la pressione `A.E` case 20 non chiama `close()`/`disconnect()`. Anche `N5.b.N()` (distruzione sessione) rilascia solo il `SoundPool`, non il BLE. L'unico percorso esplicito di disconnessione trovato (`C1347u.c(...)` / `j0.u(...)`) appartiene al ViewModel dell'app telefono (`p037e6.j0`), non ad Android Auto.
- **Riuso della connessione**: alla pressione successiva `deviceManager.b(...)` trova il GATT ancora connesso e riusa la sessione; se nel frattempo è caduta (fuori portata, app telefono, ecc.) si ricollega prima di inviare il comando.
- **Indication attiva**: il descrittore CCCD su `E2` resta sottoscritto; il telecomando vede un link BLE attivo e resta sveglio.

In sintesi: Android Auto non usa un keepalive applicativo; sfrutta il fatto che la sessione Auto tiene vivo il processo dell'app e che il codice non chiude mai il GATT dopo il primo collegamento. Il collegamento resta quindi aperto per tutta la sessione (finché processo/stack BLE/telecomando non lo perdono).

Nel caso di Home Assistant, dove il link viene chiuso dallo stack/telecomando dopo circa 20 secondi di inattività, l'integrazione compensa con **connessione sempre attiva + ping cifrato ogni 10 secondi + riconnessione automatica** (dalla versione `0.2.8`/`0.2.9`).

## 5. Classi decompilate rilevanti

| Classe | Ruolo |
| --- | --- |
| `it.onecontrol.and.sicecloud.auto.AndroidAutoService` | `CarAppService` / entry point Auto |
| `N5.b` | `Session` Android Auto |
| `N5.g` | ViewModel / `GridTemplate` della schermata Auto |
| `N5.c` | Click listener dei pulsanti Auto |
| `A.E` (case 20) | Use case "premi azione" da Android Auto |
| `R5.m` | Richiesta "premi azione" (`0x01`, `0x04`) |
| `R5.a` | Famiglia comandi (system info `0xFF` + id `0x14`, `0x0C`, ecc.) |
| `R5.d` | Richiesta raw chiave con PIN (`0x90 0x02`) |
| `p096m6.c` | AES-128-ECB/PKCS5 e framing crittografico |
| `A6.c`, `p111o6.c`, `A4.n` | Framing/ricomposizione TLV |
| `p184z6.f` | Gestore periferica (connessione + richieste) |
| `p065i6.C1347u` | Connettore GATT (`connectGatt`, stato, coda) |
| `p065i6.C1336i` | `BluetoothGattCallback` |
| `p065i6.Q` | Coda di scrittura su `E1` |
| `M5.b` | UUID GATT e descrittore indication |
| `p037e6.P` / `p037e6.j0` | Flussi app telefono / verifica e chiusura connessione |
