"""Der gekürzte Telekom-Leser mit wenigen Geräten."""
import sys

from telco_radar.preise import telekom_browser as tb

nur = set(sys.argv[1:])
echt = tb.lies_geraeteliste


def wenige(seite, lauf):
    alle = echt(seite, lauf)
    print("Geräteliste:", len(alle), "Geräte, Kennung:", seite.evaluate("navigator.userAgent"),
          "webdriver:", seite.evaluate("navigator.webdriver"), flush=True)
    return [g for g in alle if g.name in nur]


tb.lies_geraeteliste = wenige
raise SystemExit(tb.main())
