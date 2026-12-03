"""Bestand der Buendel und der SIM-only-Referenzen - `geraete_tco.json`.

Warum eine EIGENE Datei
-----------------------
`data/state/geraete_db.json` traegt seit dem 10.08.2026 die Listungen (was ein
Anbieter fuer ein GERAET verlangt). Ein Buendel kommt von einer Tarifseite und hat
einen anderen Lebenszyklus und eine andere Identitaet (SKU x Anbieter x Tarif x
Ratenlaufzeit statt SKU x Anbieter). Es steht deshalb in

    data/state/geraete_tco.json    Buendel, SIM-only-Referenzen, `pruefung` (Kennzahlen
                                   der Pruefstelle), `haendler_tarife` (Stammdaten)

und nicht als weiterer Abschnitt in der Listungsdatei: `geraete_db.json` traegt 391
gewachsene Listungen und haengt an `geraete_preise.jsonl`, der ganzen Preishistorie.
Eine neue Entitaet, die diese Datei umschreibt, kann eine `listung_id` verschieben und
so still den Verlauf zerreissen (`geraete_model.farbe_aus_titel`); zwei Dateien nicht.

Die IDs ueberschneiden sich nicht (`tco_model.buendel_id`): `listung_id` zwei
Bestandteile, Buendel seit B1 fuenf, Referenz drei. Der Altbestand traegt die
vierteilige ID, wird NICHT umgeschrieben (harte Regeln 2 und 3) und beim LESEN
zugeordnet (`id_aus_satz`); die neue Form entsteht beim naechsten `save()`.

Die eine Regel, die dieses Modul von `geraete_store` unterscheidet
------------------------------------------------------------------
**Ein Buendeldatensatz zeigt EINE Messung.** Wo `GeraeteDB.upsert` einen Wert, den ein
Lauf nicht fand, stehen laesst (ein Ausfall der Extraktion ist keine Preisaenderung),
schreibt ein Lauf hier ALLE Preisfelder eines Buendels gemeinsam - auch als `None`. Der
Grund ist die Kennzahl: TCO-24 ist eine SUMME. Ein Tarifpreis von gestern plus eine
Geraeterate von heute ergibt einen Betrag, der an keinem Tag gegolten hat. Lieber eine
sichtbare Luecke (`Kosten.luecken`) als eine unsichtbare Mischung (Befund 03.09.2026);
ebenso gemeinsam die Klick-Kennzeichen (`KLICKFELDER`) und `anschluss_gemessen_am`.

`first_seen` bleibt unberuehrt: seit wann ein Angebot beobachtet wird, misst kein Lauf.

Was hier bewusst NICHT steht
----------------------------
Keine Loesch- oder Alterungslogik fuer BUENDEL: die Alterung ist seit A3 (20.09.2026)
eine ENTSCHEIDUNG DER ANSICHT (`report/geraete_tco_karten.ist_frisch`, `ALT_AB_TAGEN`):
ein altes Angebot faellt aus ab-Preis, Delta und Ranking, die Zeile bleibt ausgegraut
stehen. `mark_stale` gilt nur fuer LISTUNGEN.

Die Preishistorie steht hier sehr wohl - seit P2 (11.09.2026)
-------------------------------------------------------------
`geraete_tco.json` bleibt der AKTUELLE Stand je Buendel: die Seite liest nur ihn.
Daneben waechst `data/state/geraete_tco_historie.jsonl`, eine Zeile je (buendel_id,
datum) mit den Messfeldern, der Leitzahl `gesamt` (eingefroren aus `kosten_ueber`; seit
20.11.2026 trennt bei 1&1 `rechenweise` Stufe 2), `abgerufen_am` und `rechenweise.FELD`.
Die Schreibregeln:

* gleiches Datum je Buendel -> die Zeile wird ERSETZT: ein wiederholter Lauf am selben
  Tag (auch der Nachhollauf) ist kein zweiter Punkt, ersetzt aber keinen Beleg: der
  Belegbezug der Messung und der frueheren Laeufe des Tages bleibt an der Zeile
  (`beleg_bezug`, `tco_historie.schreibe_tag`).
* neues Datum -> neue Zeile dazu; ALTE Tage bleiben stehen; die Datei wird beim
  Zusammenfuehren gelesen, nie blind neu geschrieben.
* Keine Rueckrechnung aus frueheren Stand-Commits (Entscheidung 3, Strategie)."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .. import beleg_bezug, rechenweise, tarifwelt_bestand, tco_historie
from ..tarif_model import schreibe_buendelphasen
from ..tarifname import ohne_fehlertext
from ..tco_model import (
    Buendel,
    SimOnlyReferenz,
    buendel_id_aktuell,
    buendel_id_ohne_laufzeit,
    kosten_ueber,
    sim_only_id,
)
from .tco_beleg import beleg_widerspricht, beleglink_der_zeile
from .tco_buendel import KLICKFELDER

log = logging.getLogger(__name__)

_MESSFELDER = (
    "tarif_id",
    "tarif_id_guete",
    "tarif_monatlich",
    "tarif_listenpreis",
    "tarif_bindung_monate",
    "buendel_monatlich",
    "geraet_zuzahlung",
    "geraet_monatsrate",
    "laufzeit_monate",
    "anschlusspreis",
    "anschluss_gemessen_am",
    "plus_vorteil",
    "quelle_url",
    "abgerufen_am",
    "zustand",
    "herleitung",
)

_REFERENZ_MESSFELDER = (
    "tarif_id",
    "tarif_id_guete",
    "tarif_sim_only_monatlich",
    "anschlusspreis",
    "quelle_url",
    "abgerufen_am",
    "quelle_art",
    "bindung_monate",
    "volumen_gb",
)

_HISTORIE_NAME = "geraete_tco_historie.jsonl"
_ZEITEN = ("gemessen_um", "nachgemessen_um")


def id_aus_satz(satz: dict) -> str | None:
    """Die heutige Buendel-ID eines GESPEICHERTEN Satzes - die Lesemigration.

    Nimmt einen Stand-Eintrag aus `geraete_tco.json` ODER eine Zeile aus
    `geraete_tco_historie.jsonl` (beide tragen `id` und `laufzeit_monate`) und
    ordnet eine ID von VOR B1 (vier Segmente) dem heutigen Buendel zu.

    Die Zuordnung steht HIER, weil beide Dateien diesem Modul gehoeren: eine
    zweite Migration in der Ansicht waere eine zweite Wahrheit.

    `None` heisst "nicht zuordenbar" und ist protokolliert; der Aufrufer zaehlt es.
    """
    if not isinstance(satz, dict):
        log.warning(
            "Lesemigration B1: Satz ist kein Woerterbuch (%s)", type(satz).__name__
        )
        return None
    neu_ = buendel_id_aktuell(satz.get("id") or "", satz.get("laufzeit_monate"))
    if neu_ is None:
        log.warning(
            "Lesemigration B1: ID %r hat weder die alte noch die "
            "heutige Form - nicht zuordenbar",
            satz.get("id"),
        )
    return neu_


def basis_aus_satz(satz: dict) -> str | None:
    """Der laufzeitfreie Teil der ID eines gespeicherten Satzes.

    Der Notweg der Zeitreihe: eine gemessene Laufzeit, die im heutigen
    Stand nicht mehr steht, findet ueber ihn wenigstens Anbieter, SKU und
    Tarifnamen ihrer Schwestervariante - alles Angaben, die von der
    Laufzeit nicht abhaengen. Ein Messtag wird nicht verschwiegen, weil
    ein Anbieter seine Ratenlaufzeit geaendert hat.
    """
    if not isinstance(satz, dict):
        return None
    return buendel_id_ohne_laufzeit(satz.get("id") or "")


class TcoDB:
    """data/state/geraete_tco.json - Buendel und SIM-only-Referenzen.

    Format: {"updated", "buendel", "sim_only", "pruefung"}, "erfassung" (je Anbieter der
    Grund eines gestoerten Klick-Laufs, `analyze.klick_erfassung`), "haendler_tarife",
    "nachholen" (Pflichtanbieter ohne frisches Buendel; fehlt: nicht bestimmt),
    "gemessen_um" und "nachgemessen_um" (Anbieter -> Zeit; `messzeit`).

    Daneben fuehrt der Store die Preishistorie `geraete_tco_historie.jsonl` (Attribut
    `historie_path`): eine Zeile je (buendel_id, datum), siehe Modulkopf.
    """

    verworfene_namen: dict[str, int] = {}

    def __init__(self, path: Path, historie_path: Path | None = None):
        self.path = Path(path)
        self.historie_path = Path(historie_path or self.path.parent / _HISTORIE_NAME)
        self._buendel: dict[str, dict] = {}
        self._referenzen: dict[str, dict] = {}
        self.updated = ""
        self.pruefung: dict | None = None
        self.erfassung: dict[str, str] = {}
        self.nachholen: list[str] | None = None
        self.messzeit: dict[str, Any] = {}
        self.haendler_tarife: dict[str, dict] = {}
        self._historie_pendente: dict[tuple[str, str], dict] = {}
        self.lesbar = True
        if not self.path.exists():
            return
        try:
            roh = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("geraete_tco.json unlesbar (%s) - starte leer", exc)
            self.lesbar = False
            return
        self.verworfene_namen = ohne_fehlertext(roh)
        self.updated = roh.get("updated", "")
        self.messzeit = {k: roh[k] for k in _ZEITEN if roh.get(k)}
        pruefung = roh.get("pruefung")
        self.pruefung = pruefung if isinstance(pruefung, dict) else None
        erfassung = roh.get("erfassung")
        self.erfassung = erfassung if isinstance(erfassung, dict) else {}
        nachholen = roh.get("nachholen")
        self.nachholen = nachholen if isinstance(nachholen, list) else None
        self.haendler_tarife = tarifwelt_bestand.lies(roh.get("haendler_tarife"))
        migriert = 0
        for eintrag in map(beleglink_der_zeile, roh.get("buendel") or []):
            if beleg_widerspricht(eintrag):
                log.warning(
                    "verworfen, Beleg ist ein anderes Modell: %s", eintrag.get("id")
                )
                continue
            bid = id_aus_satz(eintrag)
            if bid is None:
                if eintrag.get("id"):
                    self._buendel[eintrag["id"]] = eintrag
                continue
            if bid != eintrag.get("id"):
                migriert += 1
                eintrag["id"] = bid
            self._buendel[bid] = eintrag
        if migriert:
            log.info(
                "Lesemigration B1: %d von %d Buendel-Eintraegen auf "
                "die Laufzeit-ID gehoben (%s bleibt bis zum naechsten "
                "save() unveraendert)",
                migriert,
                len(self._buendel),
                self.path.name,
            )
        for eintrag in roh.get("sim_only") or []:
            if eintrag.get("id"):
                self._referenzen[eintrag["id"]] = eintrag

    def buendel(self) -> list[dict]:
        return sorted(
            self._buendel.values(),
            key=lambda e: (e.get("anbieter", ""), e.get("id", "")),
        )

    def referenzen(self) -> list[dict]:
        return sorted(
            self._referenzen.values(),
            key=lambda e: (e.get("anbieter", ""), e.get("id", "")),
        )

    def nach_id(self, buendel_id: str) -> dict | None:
        return self._buendel.get(buendel_id)

    def referenz(self, anbieter: str, tarif_name: str) -> dict | None:
        """Der Massstab fuer ein Buendel dieses Anbieters und Tarifs."""
        return self._referenzen.get(sim_only_id(anbieter, tarif_name))

    def historie_lage(self) -> dict:
        """Die Lage der Buendel-Historie: seit wann sie laeuft, wie viele
        Messtage und Buendel stehen (O4, STRATEGIE_GERAETE_OPTIK §3).

        Der ehrliche Satz im Verlaufs-Reiter ("Die TCO-24-Historie je
        Buendel beginnt mit dem ersten naechtlichen Lauf am …") nennt das
        ECHTE Datum aus dieser Datei - das '12.09.2026' des Entwurfs ist
        der Stand des Entwurfstages, keine Wahrheit ueber jeden Bestand.
        Gelesen wird hier und nicht im Renderer, weil der Pfad dieser
        Datei hier zuhause ist (derselbe Grund wie bei `historie_path`).
        Eine fehlende oder leere Datei ist kein Fehler, sondern der
        Zustand vor dem ersten Lauf.
        """
        tage: set[str] = set()
        ids: set[str] = set()
        if tco_historie.vorhanden(self.historie_path):
            try:
                text = tco_historie.zeilen(self.historie_path)
            except OSError:
                text = []
            for zeile in text:
                zeile = zeile.strip()
                if not zeile:
                    continue
                try:
                    satz = json.loads(zeile)
                except json.JSONDecodeError:
                    continue
                if satz.get("datum"):
                    tage.add(str(satz["datum"]))
                bid = id_aus_satz(satz) if satz.get("id") else None
                if bid:
                    ids.add(bid)
                elif satz.get("id"):
                    ids.add(str(satz["id"]))
        return {
            "messtage": len(tage),
            "seit": min(tage) if tage else "",
            "buendel": len(ids),
        }

    def upsert_buendel(self, buendel, today: str) -> tuple[int, set]:
        """Buendel aufnehmen oder auffrischen.

        Gibt (Zahl der NEU aufgenommenen, IDs aller in diesem Aufruf gesehenen) zurueck
        - dieselbe Bauform wie `GeraeteDB.upsert`, damit ein spaeterer Sammellauf beide
        gleich behandeln kann.
        """
        neu = 0
        gesehen: set[str] = set()
        for satz in buendel:
            if not isinstance(satz, Buendel):
                raise TypeError(f"kein Buendel: {type(satz).__name__}")
            if (
                satz.geraet_zuzahlung is not None
                or satz.geraet_monatsrate is not None
                or satz.buendel_monatlich is not None
            ) and not (satz.tarif_id or "").strip():
                raise ValueError(
                    f"Geraetepreis ohne aufloesbaren Tarif: {satz.id} "
                    f"(tarif_name={satz.tarif_name!r}). Ein Buendelpreis "
                    f"ohne tarif_id wird verworfen, nicht gespeichert."
                )

        for satz in buendel:
            if beleg_widerspricht(
                {"sku_id": satz.sku_id, "quelle_url": satz.quelle_url}
            ):
                log.warning("verworfen, Beleg ist ein anderes Modell: %s", satz.id)
                continue
            bid = satz.id
            eintrag = self._buendel.get(bid)
            if eintrag is None:
                eintrag = {
                    "id": bid,
                    "sku_id": satz.sku_id,
                    "anbieter": satz.anbieter,
                    "tarif_name": satz.tarif_name,
                    "first_seen": today,
                }
                self._buendel[bid] = eintrag
                neu += 1
            gesehen.add(bid)
            self._schreibe_messung(eintrag, satz, _MESSFELDER)
            for f in (*KLICKFELDER, "kundengruppe", "lesungsvermerke"):
                eintrag.pop(f, None)
                eintrag.update({f: getattr(satz, f)} if getattr(satz, f) else {})
            eintrag["rabatte"] = [asdict(r) for r in satz.rabatte]
            eintrag["aktionen"] = [asdict(a) for a in satz.aktionen]
            eintrag["last_verified"] = today
            zeile = self._historie_zeile(satz, today, beleg_bezug.lauf_kennung())
            beleg_bezug.merke(self._historie_pendente, (bid, today), zeile)
        return neu, gesehen

    def setze_referenzen(self, referenzen, today: str) -> int:
        """SIM-only-Referenzen aufnehmen oder auffrischen. Gibt die Zahl der
        neu aufgenommenen zurueck."""
        neu = 0
        for satz in referenzen:
            if not isinstance(satz, SimOnlyReferenz):
                raise TypeError(f"keine SimOnlyReferenz: {type(satz).__name__}")
            rid = satz.id
            eintrag = self._referenzen.get(rid)
            if eintrag is None:
                eintrag = {
                    "id": rid,
                    "anbieter": satz.anbieter,
                    "tarif_name": satz.tarif_name,
                    "first_seen": today,
                }
                self._referenzen[rid] = eintrag
                neu += 1
            self._schreibe_messung(eintrag, satz, _REFERENZ_MESSFELDER)
            eintrag["rabatte"] = [asdict(r) for r in satz.rabatte]
            eintrag["last_verified"] = today
        return neu

    def ersetze_referenzen(self, referenzen, today: str) -> tuple[int, int]:
        """Den Referenzbestand VOLLSTAENDIG neu setzen. Gibt (neu, entfernt).

        Warum hier ersetzt und sonst nirgends in diesem Projekt gelöscht
        wird: die SIM-only-Referenzen sind ABGELEITET. Sie entstehen bei
        jedem Lauf neu aus `data/state/tarife.jsonl` und sind kein eigener
        Messwert - anders als eine Listung, deren Verschwinden selbst eine
        Nachricht ist (`GeraeteDB.mark_stale` altert deshalb in zwei
        Stufen, statt zu loeschen).

        Ohne diese Methode waechst der Bestand bei jeder Umbenennung: am
        04.09.2026 standen nach zwei Laeufen 40 Referenzen zu 32 Tarifen
        auf der Seite, darunter fuenfzehn, die aus dem Tarifbestand
        laengst verschwunden waren. Aufgefallen ist es beim ANSEHEN der
        Tafel - kein Test hat es gemeldet, weil beide Laeufe fuer sich
        richtig gerechnet haben.

        Sobald eine ZWEITE Quelle Referenzen liefert (etwa ein Adapter,
        der den SIM-only-Preis von der Anbieterseite liest), gehoert an
        diese Stelle eine Herkunft und kein pauschales Ersetzen mehr.
        Heute gibt es genau eine Quelle.
        """
        neu = self.setze_referenzen(referenzen, today)
        gewuenscht = {satz.id for satz in referenzen}
        veraltet = [rid for rid in self._referenzen if rid not in gewuenscht]
        for rid in veraltet:
            del self._referenzen[rid]
        return neu, len(veraltet)

    @staticmethod
    def _schreibe_messung(eintrag: dict, satz, felder: tuple) -> None:
        """Alle Messfelder gemeinsam, auch die leeren - siehe Modulkopf."""
        eintrag.update({feld: getattr(satz, feld) for feld in felder})
        schreibe_buendelphasen(eintrag, satz)
        eintrag.update(rechenweise.felder(satz))

    @staticmethod
    def _historie_zeile(satz: Buendel, datum: str, lauf_id: str = "") -> dict:
        """Eine Zeile der Preishistorie - siehe Modulkopf (P2).

        Die Messfelder kommen aus derselben Positivliste wie der Stand (`_MESSFELDER`):
        ein neues Messfeld muss in BEIDEN landen. `gesamt` ist die Leitzahl der Messung,
        eingefroren aus `kosten_ueber` (die Rechnung bleibt dort); `None` (Messung ohne
        jeden Posten) ist eine ehrliche Luecke. Dazu der Belegbezug (`beleg_bezug`).
        """
        zeile: dict = {"id": satz.id, "datum": datum}
        TcoDB._schreibe_messung(zeile, satz, _MESSFELDER)
        zeile["gesamt"] = kosten_ueber(satz).gesamt
        zeile.update(beleg_bezug.bezug_aus_buendel(satz, lauf_id))
        return zeile

    def save(self, today: str, gemessen_um: str = "") -> bool:
        """Schreibt die Datei - aber nur, wenn sie etwas zu sagen hat.

        Ein leerer Bestand legt KEINE Datei an: zwei leere Listen sehen im Repo aus
        wie ein Ergebnis und sind keins. `gemessen_um` (ISO, Ende des Messlaufs) liest
        die Gegenprobe; ohne Angabe (Nachhollauf) bleibt es stehen (`messzeit`).

        Seit P2 schreibt `save` ZUSAETZLICH die vorgemerkten Historienzeilen in
        `geraete_tco_historie.jsonl`. Die Stand-Datei wird ZUERST gesichert: ein
        Fehler an der Historie darf den Messtag nicht kosten.
        """
        if not self._buendel and not self._referenzen:
            return False
        self.updated = today
        if gemessen_um:
            self.messzeit = {"gemessen_um": gemessen_um}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        daten = {
            "updated": today,
            **self.messzeit,
            "buendel": self.buendel(),
            "sim_only": self.referenzen(),
            **({"pruefung": self.pruefung} if self.pruefung else {}),
            **({"erfassung": self.erfassung} if self.erfassung else {}),
            **({"nachholen": self.nachholen} if self.nachholen is not None else {}),
            **tarifwelt_bestand.feld(self.haendler_tarife),
        }
        self.path.write_text(
            json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        self._schreibe_historie()
        return True

    def _schreibe_historie(self) -> bool:
        """Fuegt die Messungen dieses Laufs in die Historie ein, je Messtag
        in die Tagesdatei (`tco_historie`); die Altdatei bleibt unberuehrt.

        True heisst geschrieben, False heisst "nichts zu schreiben" ODER
        "nicht angefasst" - eine unlesbare Historie wird uebersprungen und
        NICHT durch eine nur-neue ersetzt: das Zusammenfuegen haette den
        Rest der Datei vernichtet, gegen genau das ist P2 gebaut. Der
        Schaden ist im Protokoll sichtbar, der Bestand trotzdem gesichert.

        Ein Schreibfehler (Platte, Rechte) wirft dagegen - er darf nicht
        als Erfolg durchgehen.
        """
        if not self._historie_pendente:
            return False
        je_tag: dict[str, list[dict]] = {}
        for (_, datum), satz in self._historie_pendente.items():
            je_tag.setdefault(datum, []).append(satz)
        geschrieben = [
            tco_historie.schreibe_tag(self.historie_path, datum, saetze)
            for datum, saetze in sorted(je_tag.items())
        ]
        return any(geschrieben)
