#!/usr/bin/env python3
"""Schemat połączeń modułu (poglądowy) -> docs/schemat_polaczen.pdf

  .venv/bin/python docs/schemat_polaczen.py
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schemat_polaczen.pdf")

C = {"pwr": "#d62728", "gnd": "#222222", "sck": "#1f77b4", "ws": "#ff7f0e",
     "wsn": "#9467bd", "sda": "#2ca02c", "sdb": "#17703a", "i2c": "#8c564b",
     "int": "#e377c2", "v5": "#bcbd22", "vb": "#e6550d"}


def box(ax, x, y, w, h, title, sub="", fc="#f4f4f4", ec="#333", fs=10):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3", fc=fc, ec=ec, lw=1.4))
    ax.text(x + w / 2, y + h - 1.2, title, ha="center", va="top", fontsize=fs, weight="bold")
    if sub:
        ax.text(x + w / 2, y + h - 3.0, sub, ha="center", va="top", fontsize=7.2, color="#333",
                linespacing=1.25)


def wire(ax, pts, color, lw=1.6, ls="-"):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=color, lw=lw, ls=ls, solid_capstyle="round", zorder=3)


def dot(ax, x, y, color):
    ax.plot([x], [y], "o", ms=4.5, color=color, zorder=4)


def pin(ax, x, y, text, side="r", color="#000", fs=7.5):
    ha = "left" if side == "r" else "right"
    dx = 0.5 if side == "r" else -0.5
    ax.text(x + dx, y, text, ha=ha, va="center", fontsize=fs, color=color, zorder=5)


def ground(ax, x, y, color=C["gnd"]):
    wire(ax, [(x, y), (x, y - 1.0)], color, lw=1.4)
    for i, w in enumerate((1.2, 0.8, 0.4)):
        ax.plot([x - w, x + w], [y - 1.0 - 0.45 * i] * 2, color=color, lw=1.4, zorder=3)


def resistor(ax, x0, x1, y, label, color):
    xm = (x0 + x1) / 2
    ax.add_patch(Rectangle((xm - 1.4, y - 0.55), 2.8, 1.1, fc="white", ec=color, lw=1.6, zorder=4))
    ax.text(xm, y + 1.2, label, ha="center", va="bottom", fontsize=7.5, color=color, weight="bold")


def cap(ax, x, y_top, label, color=C["pwr"]):
    wire(ax, [(x, y_top), (x, y_top - 1.6)], color)
    ax.plot([x - 0.9, x + 0.9], [y_top - 1.6] * 2, color=color, lw=2)
    ax.plot([x - 0.9, x + 0.9], [y_top - 2.1] * 2, color=C["gnd"], lw=2)
    ground(ax, x, y_top - 2.1)
    ax.text(x + 1.1, y_top - 1.85, label, ha="left", va="center", fontsize=7)


def page_schematic(pdf):
    fig = plt.figure(figsize=(16.54, 11.69))       # A3 poziomo
    ax = fig.add_axes([0.01, 0.01, 0.98, 0.98])
    ax.set_xlim(0, 104)
    ax.set_ylim(0, 74)
    ax.axis("off")
    ax.text(1, 73, "Moduł mikrofonowy pod dronem — schemat połączeń (poglądowy)", fontsize=16,
            weight="bold", va="top")
    ax.text(1, 70.6, "STM32H743 (WeAct MiniSTM32H743) · 4 × INMP441 (I2S, SAI1) · MPU6050 + kompas QMC5883L (I2C1) · "
            "akumulator 2S: LDO 3,3 V dla mikrofonów, przetwornica 5 V dla reszty. Szczegóły i uzasadnienia na stronie 2.",
            fontsize=9, va="top", color="#333")

    # ---------- zasilanie ----------
    box(ax, 1.5, 55, 11, 8.5, "Akumulator 2S", "Li-ion 2 × 18650\n6,0–8,4 V (nom. 7,4)\n+ BMS 2S, bezpiecznik",
        fc="#fff3e0", fs=9)
    wire(ax, [(12.8, 61), (14.5, 61)], C["vb"]); pin(ax, 12.9, 61.9, "+", fs=9, color=C["vb"])
    dot(ax, 14.5, 61, C["vb"])
    # gałąź A: RC -> LDO -> 3V3_MIC
    wire(ax, [(14.5, 61), (14.5, 64), (23.7, 64)], C["vb"])
    resistor(ax, 16, 22, 64, "47 Ω", C["vb"])
    cap(ax, 22.8, 64, "")
    ax.text(16, 61.2, "+10 µF", fontsize=6.4, color="#444")
    box(ax, 24, 61.2, 10.5, 6.2, "LDO 3,3 V", "MIC5205-3.3\nlub HT7333", fc="#ffe9e9", fs=8.5)
    wire(ax, [(34.8, 64), (44, 64)], C["pwr"])
    ground(ax, 29.2, 60.9)
    # gałąź B: przetwornica 5 V
    wire(ax, [(14.5, 61), (14.5, 56), (16.7, 56)], C["vb"])
    box(ax, 17, 51.5, 14, 7.5, "Przetwornica 5 V", "buck, ≥ 4 A\nmusi działać od Vin = 6 V\nmodel: do wyboru",
        fc="#fff3e0", fs=8.5)
    ground(ax, 20, 51.2)
    wire(ax, [(27, 51.2), (27, 18)], C["v5"], lw=1.9)
    ax.text(27.4, 50.2, "5V", fontsize=7.5, color=C["v5"], weight="bold")
    wire(ax, [(44, 64), (99, 64)], C["pwr"], lw=2.2)
    dot(ax, 44, 64, C["pwr"])
    ax.text(47, 64.6, "3V3_MIC  (z osobnego LDO — tylko mikrofony i bramka)", fontsize=8.5, color=C["pwr"],
            weight="bold", va="bottom")
    cap(ax, 44, 64, "10 µF + 100 nF")
    # Arduino UNO Q (etap 9)
    ax.add_patch(FancyBboxPatch((2, 46.8), 12.5, 5.6, boxstyle="round,pad=0.3", fc="#f7f7f7", ec="#666",
                                lw=1.2, ls="--"))
    ax.text(8.25, 51.9, "Arduino UNO Q (etap 9)", ha="center", va="top", fontsize=8, weight="bold")
    ax.text(8.25, 50.2, "zasilanie 5 V (pin 5V / USB-C)\nUSB do STM32 przez hub", ha="center", va="top",
            fontsize=6.4)
    wire(ax, [(27, 49), (14.8, 49)], C["v5"], ls="--"); dot(ax, 27, 49, C["v5"])
    # wspólna masa: minus akumulatora -> szyna u dołu
    wire(ax, [(1.2, 57), (0.6, 57), (0.6, 3), (60, 3)], C["gnd"], lw=1.8)
    pin(ax, 1.3, 56.1, "−", fs=9)
    ax.text(33.5, 4.2, "WSPÓLNA MASA (GND) — punkt gwiazdy przy minusie akumulatora; masy LDO, przetwornicy, "
            "STM32, czujników i mikrofonów", fontsize=7.5, weight="bold")

    # ---------- STM32 ----------
    box(ax, 30, 9, 26, 40, "STM32H743VIT6", "płytka WeAct MiniSTM32H743\nHSE 25 MHz, 480 MHz", fc="#e8f0fe")
    # prawe piny (SAI1)
    right = {"sck": (44, "PE5  SAI1_SCK_A"), "ws": (40, "PE4  SAI1_FS_A"),
             "sda": (36, "PE6  SAI1_SD_A"), "sdb": (30, "PE3  SAI1_SD_B")}
    for k, (y, t) in right.items():
        pin(ax, 56, y, "", "r")
        ax.text(55.6, y, t, ha="right", va="center", fontsize=8, color=C[k], weight="bold")
    ax.text(55.6, 28.4, "(etap 6: najpierw usunąć\nrezystor diody LED na PE3)", ha="right", va="top", fontsize=6.6,
            color=C["sdb"])
    # lewe piny
    left = {"scl": (44, "PB8  I2C1_SCL"), "sdaI": (41, "PB9  I2C1_SDA"), "int": (38, "PA0  EXTI (INT)"),
            "3v3": (34, "3V3 (wyjście LDO płytki)"), "5v": (30, "5V (z przetwornicy)"), "gnd": (14, "GND")}
    for k, (y, t) in left.items():
        ax.text(30.4, y, t, ha="left", va="center", fontsize=8, weight="bold")
    box(ax, 33, 9.5, 20, 4.2, "USB-C (OTG FS PA11/PA12)", "", fc="#dfe7f7", fs=8)
    ax.text(43, 8.2, "do laptopa (dane CDC). VBUS → 5V przez diodę na płytce — SPRAWDZIĆ", ha="center",
            fontsize=7.2, va="top", color="#a00")
    wire(ax, [(30, 14), (28.5, 14), (28.5, 3), (33, 3)], C["gnd"], lw=1.8)
    dot(ax, 33, 3, C["gnd"])

    # ---------- czujniki I2C ----------
    box(ax, 2, 31, 15, 14, "MPU6050 (GY-521)", "adres 0x68\nAD0 → GND", fc="#eef7ee")
    box(ax, 2, 13, 15, 13, "Kompas QMC5883L", "MicoAir M10 Ultra (GPS+kompas)\n0x0D, TX/RX GPS — niepodł.", fc="#eef7ee")
    # MPU: SCL 44, SDA 41, INT 38, VCC 34, GND
    for y, t in ((44, "SCL"), (41, "SDA"), (38, "INT"), (34, "VCC")):
        ax.text(16.6, y, t, ha="right", va="center", fontsize=7.5)
    wire(ax, [(17.3, 44), (30, 44)], C["i2c"])
    wire(ax, [(17.3, 41), (30, 41)], C["sda"])
    wire(ax, [(17.3, 38), (30, 38)], C["int"])
    wire(ax, [(17.3, 34), (30, 34)], C["pwr"])
    ground(ax, 9.5, 30.6)
    # kompas: SCL 23, SDA 21, 5V 18, GND
    for y, t in ((23, "SCL"), (21, "SDA"), (18, "5V")):
        ax.text(16.6, y, t, ha="right", va="center", fontsize=7.5)
    wire(ax, [(21, 44), (21, 23), (17.3, 23)], C["i2c"]); dot(ax, 21, 44, C["i2c"])
    wire(ax, [(24, 41), (24, 21), (17.3, 21)], C["sda"]); dot(ax, 24, 41, C["sda"])
    wire(ax, [(30, 30), (27, 30)], C["v5"]); dot(ax, 27, 30, C["v5"])
    wire(ax, [(27, 18), (17.3, 18)], C["v5"])
    ground(ax, 9.5, 12.6)
    ax.text(2, 10, "Podciąganie I2C: rezystory na module GY-521\n(zmierzone ~3,1 kΩ do VCC). I2C 400 kHz.",
            fontsize=7, va="top", color="#444")

    # ---------- mikrofony ----------
    mic_y = {1: 51, 2: 39, 3: 27, 4: 15}
    x_sck, x_ws, x_wsn, x_sd = 70, 72.5, 75, 77
    for n, y0 in mic_y.items():
        fc = "#fdeef4" if n in (1, 3) else "#f1eafa"
        box(ax, 79, y0, 17, 8.5, f"Mikrofon {n} — INMP441", "", fc=fc, fs=9)
        ax.text(87.5, y0 + 2.6, "L/R: NIE podłączać\n(na płytce = GND)", ha="center", va="center",
                fontsize=6.4, color="#a00")
        for dy, t in ((6.0, "SCK"), (4.0, "WS"), (2.0, "SD")):
            ax.text(79.4, y0 + dy - 1.0, t, ha="left", va="center", fontsize=7.2)
        ax.text(95.6, y0 + 5.0, "VDD", ha="right", va="center", fontsize=7.2)
        ax.text(95.6, y0 + 2.0, "GND", ha="right", va="center", fontsize=7.2)
        # VDD -> szyna 3V3_MIC (x = 99)
        wire(ax, [(96.3, y0 + 5.0), (99, y0 + 5.0)], C["pwr"]); dot(ax, 99, y0 + 5.0, C["pwr"])
        wire(ax, [(96.3, y0 + 2.0), (97.5, y0 + 2.0)], C["gnd"]); ground(ax, 97.5, y0 + 2.0)
        ax.text(100.2, y0 + 3.2, "100 nF\nVDD–GND", fontsize=6.4, va="center", color=C["pwr"])
        slot = "slot 0" if n in (1, 3) else "slot 1"
        line = "SD_A" if n in (1, 2) else "SD_B"
        ax.text(87.5, y0 - 0.6, f"{line}, {slot}" + ("" if n in (1, 3) else " (WS odwrócony)"),
                ha="center", va="top", fontsize=7, color=C["sda"] if n in (1, 2) else C["sdb"])
    wire(ax, [(99, 64), (99, mic_y[4] + 5.0)], C["pwr"], lw=2.2)

    pin_y = {k: {"sck": y0 + 5.0, "ws": y0 + 3.0, "sd": y0 + 1.0} for k, y0 in mic_y.items()}
    # SCK — do wszystkich
    wire(ax, [(56, 44), (x_sck, 44)], C["sck"])
    wire(ax, [(x_sck, pin_y[4]["sck"]), (x_sck, pin_y[1]["sck"])], C["sck"])
    for n in mic_y:
        wire(ax, [(x_sck, pin_y[n]["sck"]), (78.7, pin_y[n]["sck"])], C["sck"]); dot(ax, x_sck, pin_y[n]["sck"], C["sck"])
    dot(ax, x_sck, 44, C["sck"])
    # WS: PE4 -> 33 Ω -> mikrofony 1 i 3 + wejście bramki
    wire(ax, [(56, 40), (x_ws, 40)], C["ws"])
    resistor(ax, 57, 62.5, 40, "33 Ω", C["ws"])
    wire(ax, [(x_ws, pin_y[3]["ws"]), (x_ws, pin_y[1]["ws"])], C["ws"])
    for n in (1, 3):
        wire(ax, [(x_ws, pin_y[n]["ws"]), (78.7, pin_y[n]["ws"])], C["ws"]); dot(ax, x_ws, pin_y[n]["ws"], C["ws"])
    dot(ax, x_ws, 40, C["ws"])
    # bramka 74AHC04
    gx, gy = 61, 12
    box(ax, gx, gy, 8, 9, "74AHC04", "SN74AHC04N\nDIP-14", fc="#fff9db", fs=8.5)
    wire(ax, [(64.5, 40), (64.5, 22.6), (59.5, 22.6), (59.5, 17), (gx - 0.3, 17)], C["ws"]); dot(ax, 64.5, 40, C["ws"])
    ax.text(gx + 0.2, 17, "1A", fontsize=6.5, va="center")
    ax.text(gx + 7.8, 17, "1Y", fontsize=6.5, va="center", ha="right")
    wire(ax, [(gx + 8.3, 17), (x_wsn, 17)], C["wsn"])
    wire(ax, [(x_wsn, 17), (x_wsn, pin_y[2]["ws"])], C["wsn"])
    for n in (2, 4):
        wire(ax, [(x_wsn, pin_y[n]["ws"]), (78.7, pin_y[n]["ws"])], C["wsn"]); dot(ax, x_wsn, pin_y[n]["ws"], C["wsn"])
    ax.text(x_wsn + 0.3, 23.2, "WS\nodwr.", fontsize=6.5, color=C["wsn"], va="top")
    # zasilanie bramki z 3V3_MIC
    wire(ax, [(66.5, 64), (66.5, gy + 9.3)], C["pwr"]); dot(ax, 66.5, 64, C["pwr"])
    ax.text(66.8, gy + 10.3, "VCC (14)", fontsize=6.5, color=C["pwr"])
    wire(ax, [(65, gy - 0.3), (65, 9)], C["gnd"]); ground(ax, 65, 9)
    ax.text(65.4, 9.6, "GND (7)", fontsize=6.5)
    ax.text(gx - 1, gy - 3.2, "100 nF między pin 14 a 7\nwejścia 3,5,9,11,13 → GND", fontsize=6.4, va="top")
    # SD_A: mikrofony 1+2 -> PE6, SD_B: 3+4 -> PE3
    wire(ax, [(56, 36), (x_sd, 36), (x_sd, pin_y[1]["sd"])], C["sda"])
    for n in (1, 2):
        wire(ax, [(x_sd, pin_y[n]["sd"]), (78.7, pin_y[n]["sd"])], C["sda"]); dot(ax, x_sd, pin_y[n]["sd"], C["sda"])
    wire(ax, [(56, 30), (x_sd, 30), (x_sd, pin_y[4]["sd"])], C["sdb"], ls="--")
    for n in (3, 4):
        wire(ax, [(x_sd, pin_y[n]["sd"]), (78.7, pin_y[n]["sd"])], C["sdb"], ls="--"); dot(ax, x_sd, pin_y[n]["sd"], C["sdb"])
    ax.text(56.5, 34.9, "pull-down (CubeMX)", fontsize=6.4, color=C["sda"])

    # legenda
    items = [("pwr", "zasilanie 3,3 V"), ("v5", "5 V (przetwornica)"), ("vb", "akumulator 6–8,4 V"), ("gnd", "masa"), ("sck", "SCK — zegar bitowy"),
             ("ws", "WS — zegar ramki"), ("wsn", "WS odwrócony"), ("sda", "SD_A — dane mik. 1/2"),
             ("sdb", "SD_B — dane mik. 3/4"), ("i2c", "I2C SCL"), ("int", "przerwanie MPU")]
    lx, ly = 45, 69.0
    for i, (k, t) in enumerate(items):
        col, row = i % 6, i // 6
        xx, yy = lx + col * 9.1, ly - row * 1.5
        ax.plot([xx, xx + 2.0], [yy] * 2, color=C[k], lw=2.2, ls="--" if k == "sdb" else "-")
        ax.text(xx + 2.4, yy, t, fontsize=6.8, va="center")
    ax.text(lx - 1, ly, "Legenda:", fontsize=7.5, weight="bold", va="center", ha="right")
    ax.text(103.5, 2.0, "kropka = połączenie, krzyżówka bez kropki = brak połączenia", fontsize=6.6,
            ha="right", color="#444")
    ax.text(103.5, 0.6, "linia przerywana = jeszcze niepodłączone (etap 6)", ha="right", fontsize=7, color="#555")
    pdf.savefig(fig)
    plt.close(fig)


TEXT = [
    ("1. Zasilanie (akumulator 2S, ~7,4 V)", [
        "Akumulator 2 × Li-ion szeregowo: 6,0 V (rozładowany) … 8,4 V (naładowany). Obowiązkowo BMS 2S (ochrona "
        "przed nadmiernym rozładowaniem, zwarciem, z balansowaniem) i bezpiecznik zaraz za akumulatorem.",
        "Gałąź A — mikrofony: filtr RC 47 Ω + 10 µF → osobne LDO 3,3 V → szyna 3V3_MIC (4 × INMP441 + 74AHC04). "
        "LDO nie ma tętnień jak przetwornica; RC przed nim odcina zakłócenia, które przetwornica wprowadza na "
        "przewody akumulatora (LDO słabo tłumi wysokie częstotliwości). Pobór ~6 mA → spadek na 47 Ω ≈ 0,3 V, "
        "moc w LDO ≈ 30 mW.",
        "LDO musi wytrzymać > 8,4 V na wejściu: np. MIC5205-3.3 (do 16 V, niski szum) albo HT7333 (do 12 V, TO-92, "
        "wygodny na płytkę stykową). Nie: MCP1700/LP5907/TLV755 (max 5,5–6 V).",
        "Gałąź B — reszta: przetwornica obniżająca 5 V → pin 5V płytki WeAct (jej LDO robi 3,3 V dla STM32 i MPU6050), "
        "moduł MicoAir (GPS + kompas, wymaga 5 V) i Arduino UNO Q (pin 5V lub USB-C, do 3 A).",
        "Przetwornica: ≥ 4 A (UNO Q do 3 A + reszta), i musi dawać 5 V już przy 6,0 V na wejściu (zapas tylko 1 V) — "
        "sprawdzić w karcie spadek napięcia przy pełnym prądzie. UNO Q przez VIN odpada: VIN wymaga min. 7 V, "
        "a akumulator schodzi do 6,0 V.",
        "MPU6050 dalej z 3V3 płytki WeAct (te same poziomy logiczne co STM32).",
        "Gdy płytka ma 5 V z przetwornicy i jednocześnie USB do laptopa: VBUS nie może zasilać się „wstecz”. "
        "Na płytce WeAct przy USB jest prawdopodobnie dioda Schottky (VBUS → 5V) — do sprawdzenia przed pierwszym "
        "podłączeniem.",
        "WSPÓLNA MASA w jednym punkcie (minus akumulatora): przetwornica, LDO, STM32, czujniki, mikrofony. "
        "Przewód masy mikrofonów/LDO poprowadzić osobno, nie przez przetwornicę; mikrofony z dala od cewki przetwornicy.",
    ]),
    ("2. Mikrofony INMP441 — magistrala I2S (SAI1)", [
        "STM32 jest masterem: generuje SCK (PE5, 1,024 MHz = 64 × 16 kHz) i WS (PE4, 16 kHz) dla wszystkich mikrofonów.",
        "Na jednej linii danych są 2 mikrofony: jeden nadaje, gdy WS = 0 (slot 0), drugi, gdy WS = 1 (slot 1). "
        "Mikrofon, który nie nadaje, odłącza się od linii (stan wysokiej impedancji).",
        "Twoje moduły mają L/R zwarte do GND na płytce → wszystkie nadają przy WS = 0. Dlatego mikrofony 2 i 4 "
        "dostają WS przez negator 74AHC04: „myślą”, że nadają w lewym kanale, a w praktyce trafiają w slot 1.",
        "UWAGA: pinu L/R nie podłączać do 3,3 V — jest zwarty z masą na module (to było przyczyną gorącego przewodu).",
        "Bramka: SN74AHC04N (AHC, 2–5,5 V). NIE 74HCT04/AHCT04/LS04 (wymagają 5 V). Nieużywane wejścia "
        "do GND (wejście CMOS nie może wisieć). Opóźnienie ~10 ns przy zapasie 488 ns między zboczami SCK.",
        "Spodziewane stałe przesunięcie mikrofonów 2 i 4 o ~½ próbki (31 µs) — zmierzymy testem pair i odejmiemy.",
        "33 Ω szeregowo w WS przy PE4: łagodzi zbocza i odbicia na przewodach do kilku mikrofonów (na krótkich "
        "przewodach działa i bez niego).",
        "SD_A (PE6): mikrofony 1 i 2. SD_B (PE3): mikrofony 3 i 4 — w etapie 6, po usunięciu rezystora diody LED "
        "z PE3. Na PE6/PE3 wewnętrzny pull-down: gdy żaden mikrofon nie nadaje, linia ma stan 0.",
        "Moduł INMP441 ma też własny rezystor 100 kΩ (SD do masy) i kondensatory przy VDD.",
    ]),
    ("3. Czujniki na I2C1 (PB8 SCL, PB9 SDA, 400 kHz)", [
        "MPU6050 (GY-521): VCC 3,3 V z płytki, AD0 → GND (adres 0x68), INT → PA0 (przerwanie co 5 ms, 200 Hz).",
        "Kompas QMC5883L (MicoAir M10 Ultra): 5 V z przetwornicy, SCL/SDA wspólne z MPU6050, adres 0x0D. "
        "Piny GPS (TX/RX) niepodłączone.",
        "Rezystory podciągające I2C są na GY-521 (~3,1 kΩ do 3,3 V); moduł kompasu ich nie ma.",
    ]),
    ("4. Do potwierdzenia / otwarte", [
        "Model przetwornicy 5 V (≥ 4 A, działa od 6 V) i LDO dla mikrofonów.",
        "Dioda VBUS → 5V na płytce WeAct (pomiar przed podłączeniem przetwornicy razem z USB).",
        "Etap 9: hub USB między UNO Q a STM32 — kto podaje VBUS (unikać dwóch źródeł 5 V na jednej linii).",
        "Długość przewodów do mikrofonów — przy > 20 cm rozważyć 33 Ω także w SCK i za wyjściem bramki.",
    ]),
]

PINS = [
    ("PE5", "SAI1_SCK_A", "SCK wszystkich 4 mikrofonów"),
    ("PE4", "SAI1_FS_A", "przez 33 Ω → WS mik. 1 i 3 + wejście 1A bramki"),
    ("— (1Y bramki)", "WS odwrócony", "WS mik. 2 i 4"),
    ("PE6", "SAI1_SD_A", "SD mik. 1 i 2 (pull-down)"),
    ("PE3", "SAI1_SD_B", "SD mik. 3 i 4 (etap 6, usunąć rezystor LED)"),
    ("PB8 / PB9", "I2C1 SCL / SDA", "MPU6050 + kompas"),
    ("PA0", "EXTI0", "INT MPU6050"),
    ("PA11 / PA12", "USB OTG FS", "USB-C do laptopa"),
    ("PE2", "—", "NIE używać (QSPI na płytce)"),
]


def page_text(pdf):
    fig = plt.figure(figsize=(8.27, 11.69))        # A4 pionowo
    ax = fig.add_axes([0.06, 0.03, 0.9, 0.95])
    ax.axis("off")
    y = 1.0
    ax.text(0, y, "Opis: co, jak, dlaczego", fontsize=14, weight="bold", va="top")
    y -= 0.04
    import textwrap
    for head, items in TEXT:
        ax.text(0, y, head, fontsize=10.5, weight="bold", va="top")
        y -= 0.024
        for it in items:
            lines = textwrap.wrap(it, 120)
            ax.text(0.015, y, "• " + "\n   ".join(lines), fontsize=7.2, va="top", linespacing=1.25)
            y -= 0.0122 * len(lines) + 0.005
        y -= 0.008
    ax.text(0, y, "5. Piny STM32 (ustalony pinout)", fontsize=10.5, weight="bold", va="top")
    y -= 0.022
    tab = ax.table(cellText=PINS, colLabels=["Pin", "Funkcja", "Dokąd"], cellLoc="left", colLoc="left",
                   bbox=[0, y - 0.02 * (len(PINS) + 1), 1, 0.02 * (len(PINS) + 1)],
                   colWidths=[0.17, 0.2, 0.63])
    tab.auto_set_font_size(False)
    tab.set_fontsize(7.2)
    for (r, _c), cell in tab.get_celld().items():
        if r == 0:
            cell.set_text_props(weight="bold")
            cell.set_facecolor("#e8f0fe")
    pdf.savefig(fig)
    plt.close(fig)


def main():
    with PdfPages(OUT) as pdf:
        page_schematic(pdf)
        page_text(pdf)
        d = pdf.infodict()
        d["Title"] = "Schemat połączeń — moduł mikrofonowy STM32H743"
    print(OUT)


if __name__ == "__main__":
    main()
