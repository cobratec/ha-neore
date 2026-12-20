# Changelog

## 0.1.3

- Ikona a logo na bílém podkladu, aby byly vidět i v tmavém motivu.

## 0.1.2

- Ikona a logo doplňku.
- Popis doplňku odkazuje na záložku Dokumentace (odkaz na DOCS.md v HA nefungoval).

## 0.1.1

- Z postranního panelu se otevírá rovnou hlavní stránka (volba `start_page`, výchozí `PAGE58.XML`)
  místo výběru jazyka, který při každé volbě zapisoval jazyk do regulace.
- Adresa regulace nemá výchozí hodnotu, je potřeba ji vyplnit v nastavení.

## 0.1.0

- První verze: webové rozhraní regulace NeoRé v postranním panelu Home Assistantu přes Ingress.
- Stránky regulace (XML + XSL) se převádějí na HTML na serveru, takže fungují i v prohlížečích bez XSLT.
- Automatické přihlášení do regulace a obnovení relace po vypršení.
