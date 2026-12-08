# Mäng aadressil qrandur.eu/game/

`game/` sisaldab olemasoleva [mänguhoidla](https://github.com/qrandurid/qrandurid)
avalikku brauserirakendust. Täpne lähteseis on `game/SOURCE.json` failis.
See on päris staatiline mäng aadressil `/game/`, mitte teisele domeenile suunav
iframe. GitHub Pages lisab `/game` aadressile lõpus kaldkriipsu.

Põhilehe „Mängi” nupud avavad `/game/` ning mängus on link tagasi kodulehele.
Mängu pildid, skriptid ja teegid asuvad sama kataloogi sees. Kaamera ja GPS
kasutavad HTTPS-d ning mängija antud brauserilube. Mängu teenindustöötaja ja
võrguühenduseta vahemälu on piiratud mängu kataloogiga ega halda põhilehte.

## Olemasolevad kontod ja QR-koodid

Kasutusel on sama Supabase'i projekt ja selle avalik brauserivõti. Kontosid,
mängijate punkte ega QR-koodide andmeid selleks ei muudeta. Andmebaasi SQL-faile,
lähtestamisskripte, QR-koodide partiisid ega haldusvõtmeid mängukataloogi ei lisata.

Kuna veebidomeen muutub, tuleb uuel aadressil üks kord uuesti sisse logida ning
anda uuesti kaamera/asukoha load. Kontoga seotud serverisalvestus jääb alles.
Vana domeeni külastajarežiimi brauserisalvestus ega sessioon ei kandu automaatselt
üle; autentimistokeneid ei tohi selleks URL-idesse kopeerida.

Mängu skanner tunneb endiselt ära varem trükitud vana GitHub Pagesi aadressiga
QR-koodid. Vana veebileht jääb alles, sest välise kaameraga vana QR-koodi avamine
viib ikka vanale aadressile. Uutel QR-partiidel kasuta baas-URL-i
`https://qrandur.eu/game/`. Hoia lunastamiskood URL-i fragmendis (`#redeem=…`),
mitte päringuparameetris; ära lunasta testimisel päris koode.

## Supabase'i e-posti linkide seade

Projekti omanik peab lisama **Authentication → URL Configuration → Redirect URLs**
nimekirja `https://qrandur.eu/game/`. Säilita ka
`https://qrandurid.github.io/qrandurid/`, et senised kinnitus- ja taastamislingid
töötaksid. Kui uus aadress on põhiaadress, võib määrata selle ka **Site URL**-iks.
Mäng tuletab kinnitus-/taastamislingi sihtaadressi parajasti avatud kataloogist.
Ilma selle lubatud aadressita võib Supabase saata kinnituse tagasi vanale Site URL-ile.

Neid projekti administraatori seadeid pole koodimuudatusega muudetud.
Kaardipaanide (OpenStreetMap), Supabase'i ja muusikaeelkuulamiste teenused vajavad
jätkuvalt internetti. Kohalikud testid ei tõenda teenusepakkuja SMTP-d või selle
projekti avaliku võrgu ligipääsu.

## Uuendamine ja kontroll

Esialgne `game/` sisu pärineb ülal märgitud commit'ist. Edasine arendus on kõige
lihtsam teha otse `QRandurid/Qrandur` hoidla `game/` kaustas, kust GitHub Pages
selle koos kodulehega avaldab. Algne mänguhoidla võib jääda vana aadressi jaoks
alles; hoidlate vahel puudub automaatne kahesuunaline ühendus.

Kui mängu muudetakse siiski algses lähtehoidlas, tuleb need muudatused siia
eraldi üle tuua, säilitades teenindustöötaja kataloogipiirangu ja kodulehe lingi
ning uuendades `SOURCE.json` lähteseisu. Ära kirjuta üle olemasolevaid tööfaile
ega võta üle haldusskripte.

```sh
python3 tests/game_route_smoke.py
node --test tests/game_worker.test.mjs
```

Brauseritestid kasutavad kohalikku serverit, blokeeritud välisteenuseid ja
kontrollitud vastuseid. Need ei loo ega kustuta päris kontosid, lunasta koode
ega kirjuta päris andmebaasi. Uuel avalikul aadressil tuleb lisaks kontrollida
oma olemasoleva kontoga sisselogimist ning e-posti kinnituse/parooli taastamise
tagasipöördumist pärast Redirect URLs seade täiendamist.
