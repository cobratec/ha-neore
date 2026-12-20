# NeoRé Web

Zobrazí původní webové rozhraní regulace NeoRé (Teco SoftPLC) v postranním panelu Home Assistantu.

## Proč

Stránky regulace jsou XML soubory se šablonou XSL, které dřív převáděl na HTML prohlížeč.
Chrome a Edge podporu XSLT od konce roku 2026 vypnuly, ostatní prohlížeče ji také odstraňují.
Doplněk dělá převod na serveru, takže vzhled i ovládání zůstávají stejné jako dřív, včetně
průběžně obnovovaných hodnot, změn nastavení, grafů a servisního menu.

## Nastavení

| Volba | Význam |
|---|---|
| `host` | IP adresa regulace v místní síti, např. `192.168.1.50` (případně `adresa:port`) |
| `user` | uživatel pro webové přihlášení do regulace |
| `password` | heslo k tomuto uživateli |
| `start_page` | stránka otevřená z panelu – `PAGE58.XML` hlavní česky, `PAGE137.XML` anglicky, `INDEX.XML` výběr jazyka |
| `log_level` | podrobnost logu (`info` stačí, `debug` pro hledání chyb) |

Doplněk se do regulace přihlašuje sám (stejně jako přihlašovací stránka: `SHA1(číslo relace + heslo)`)
a po vypršení relace se přihlásí znovu. Heslo zůstává v nastavení doplňku v Home Assistantu.

## Použití

Po spuštění se v postranním panelu objeví položka **NeoRé**. Přístup řídí Home Assistant –
platí stejné přihlášení a vzdálený přístup jako pro HA. Doplněk nepřijímá spojení odjinud než
z Home Assistantu (Ingress).

Odhlášení na stránkách regulace doplněk ignoruje – při dalším načtení stránky se přihlásí znovu.

## Jak to funguje

- Když prohlížeč otevírá stránku a regulace vrátí XML s odkazem na šablonu XSL, doplněk šablonu
  stáhne (a uloží do mezipaměti), převede stránku na HTML a pošle ho prohlížeči.
- Průběžné obnovování hodnot (požadavky s hlavičkou `x-tecomat`), zápisy nastavení, skripty,
  styly, obrázky a CSV logy prochází beze změny.

## Řešení problémů

- **502 „controller not reachable“:** zkontrolujte adresu regulace a že je z Home Assistantu dostupná.
- **„Controller login failed“ v logu:** špatné jméno nebo heslo v nastavení doplňku.
- Podrobnosti najdete v záložce **Log** doplňku (případně s `log_level: debug`).
