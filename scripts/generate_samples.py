"""Generate the synthetic sample corpus for the RAAPID RAG take-home.

Every person, MRN, payer and policy below is invented. Nothing here is real PHI.
Run from the repo root:  uv run python scripts/generate_samples.py   (writes into ./sample_docs/)
Needs (dev deps): reportlab, python-docx, python-pptx, openpyxl, matplotlib, pillow, numpy, fonttools
"""
from __future__ import annotations

import io
import random
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "sample_docs"
OUT.mkdir(exist_ok=True)
ASSETS = HERE / "assets"
ASSETS.mkdir(exist_ok=True)
IMG_TMP = HERE / "_img"
IMG_TMP.mkdir(exist_ok=True)
random.seed(7)
np.random.seed(7)

FOOTER = "SYNTHETIC TEST DATA - NOT A REAL PATIENT - NO REAL PHI"


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    """Load a TTF by file name; fall back to DejaVu, then to PIL's default font."""
    for cand in (name, str(ASSETS / name), "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "Arial.ttf", "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def ensure_handwriting_fonts() -> tuple[str, str]:
    """Fetch two OFL handwriting fonts (Caveat, Reenie Beanie) from npm @fontsource, convert WOFF -> TTF.

    Falls back to a normal font if npm or the network is unavailable (the scan still works for OCR tests).
    """
    import shutil
    import subprocess
    import tarfile
    import tempfile

    wanted = {"caveat.ttf": ("@fontsource/caveat", "caveat-latin-400-normal.woff"),
              "reenie.ttf": ("@fontsource/reenie-beanie", "reenie-beanie-latin-400-normal.woff")}
    for ttf, (pkg, woff) in wanted.items():
        if (ASSETS / ttf).exists():
            continue
        npm = shutil.which("npm")
        if not npm:
            continue
        with tempfile.TemporaryDirectory() as td:
            try:
                subprocess.run([npm, "pack", pkg], cwd=td, check=True, capture_output=True, shell=False)
                tgz = next(Path(td).glob("*.tgz"))
                with tarfile.open(tgz) as tf:
                    member = next(m for m in tf.getmembers() if m.name.endswith("files/" + woff))
                    tf.extract(member, td, filter="data")
                from fontTools.ttLib import TTFont
                f = TTFont(str(Path(td) / member.name))
                f.flavor = None
                f.save(str(ASSETS / ttf))
            except Exception as exc:  # noqa: BLE001
                print(f"warning: could not fetch {pkg}: {exc}; using a fallback font")
    return "caveat.ttf", "reenie.ttf"


# --------------------------------------------------------------------------- images
def chart_bnp() -> Path:
    days = ["Day 1", "Day 2", "Day 3", "Day 4", "Day 5"]
    bnp = [1840, 1420, 980, 760, 610]
    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=150)
    ax.plot(days, bnp, marker="o", color="#b23a48", linewidth=2)
    for d, v in zip(days, bnp):
        ax.annotate(str(v), (d, v), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8)
    ax.axhline(100, ls="--", color="grey", lw=1)
    ax.text(4.05, 130, "normal < 100", fontsize=7, color="grey", ha="right")
    ax.set_title("BNP trend during admission (pg/mL) - J. Testpatient-Okafor")
    ax.set_ylabel("BNP pg/mL")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    p = IMG_TMP / "bnp_trend.png"
    fig.savefig(p)
    plt.close(fig)
    return p


def chart_egfr() -> Path:
    dates = ["2025-06", "2025-09", "2025-12", "2026-03", "2026-06", "2026-09"]
    egfr = [38, 34, 31, 29, 26, 24]
    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=150)
    ax.bar(dates, egfr, color="#3d5a80")
    ax.axhspan(15, 29, color="#ee6c4d", alpha=0.15, label="CKD stage 4 range (15-29)")
    ax.axhspan(30, 44, color="#e0c341", alpha=0.15, label="CKD stage 3b range (30-44)")
    for i, v in enumerate(egfr):
        ax.text(i, v + 0.8, str(v), ha="center", fontsize=8)
    ax.set_title("eGFR trend (mL/min/1.73m2) - M. Synthetic-Alvarez")
    ax.set_ylim(0, 50)
    ax.legend(fontsize=7, loc="upper right")
    fig.tight_layout()
    p = IMG_TMP / "egfr_trend.png"
    fig.savefig(p)
    plt.close(fig)
    return p


def chart_hba1c() -> Path:
    dates = ["2025-07", "2025-10", "2026-01", "2026-04", "2026-07", "2026-10"]
    vals = [7.6, 8.1, 8.4, 8.2, 8.7, 8.9]
    fig, ax = plt.subplots(figsize=(5, 2.8), dpi=150)
    ax.plot(dates, vals, marker="s", color="#2a9d8f")
    ax.axhline(7.0, ls="--", color="grey", lw=1)
    ax.set_title("HbA1c trend (%) - MRN SYN-100231")
    ax.set_ylim(6, 10)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    p = IMG_TMP / "hba1c_trend.png"
    fig.savefig(p)
    plt.close(fig)
    return p


def chart_gaps() -> Path:
    gaps = ["Missing MEAT\nevidence", "Unsigned\nnote", "Non-specific\ndiabetes code", "Problem list\nonly", "Wrong CKD\nstage"]
    counts = [42, 27, 19, 15, 9]
    fig, ax = plt.subplots(figsize=(7, 3.4), dpi=150)
    bars = ax.barh(gaps[::-1], counts[::-1], color="#6d597a")
    ax.bar_label(bars, fontsize=8)
    ax.set_title("Top documentation gaps found in Q3 2026 internal audit (n=112 findings)")
    ax.set_xlabel("Number of findings")
    fig.tight_layout()
    p = IMG_TMP / "doc_gaps_q3.png"
    fig.savefig(p)
    plt.close(fig)
    return p


def diagram_radv() -> Path:
    W, H = 1600, 520
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    font = _font("DejaVuSans.ttf", 24)
    small = _font("DejaVuSans.ttf", 18)
    steps = ["1. CMS selects\ncontract sample", "2. Plan retrieves\nmedical records", "3. Coder validates\nMEAT + signature",
             "4. Submit up to 5\nrecords per HCC", "5. CMS medical\nrecord review", "6. Payment error\ncalculated"]
    bw, bh, gap = 220, 130, 40
    x = 30
    for i, s in enumerate(steps):
        fill = "#e0fbfc" if i % 2 == 0 else "#c2dfe3"
        d.rounded_rectangle([x, 180, x + bw, 180 + bh], 18, fill=fill, outline="#293241", width=3)
        d.multiline_text((x + bw / 2, 180 + bh / 2), s, font=font, fill="#293241", anchor="mm", align="center")
        if i < len(steps) - 1:
            d.line([x + bw + 4, 245, x + bw + gap - 6, 245], fill="#293241", width=4)
            d.polygon([(x + bw + gap - 6, 235), (x + bw + gap - 6, 255), (x + bw + gap + 2, 245)], fill="#293241")
        x += bw + gap
    d.text((W / 2, 70), "RADV (Risk Adjustment Data Validation) audit workflow - mock training diagram", font=font, fill="#293241", anchor="mm")
    d.text((W / 2, 400), "Human checkpoint: a certified coder signs off at step 3 before any record leaves the plan.", font=small, fill="#b23a48", anchor="mm")
    d.text((W / 2, 470), FOOTER, font=small, fill="grey", anchor="mm")
    p = IMG_TMP / "radv_workflow.png"
    img.save(p)
    return p


def diagram_foot_exam() -> Path:
    W, H = 900, 620
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f = _font("DejaVuSans.ttf", 20)
    for cx, label in [(250, "LEFT foot (plantar)"), (650, "RIGHT foot (plantar)")]:
        d.ellipse([cx - 90, 90, cx + 90, 520], outline="black", width=3)
        d.text((cx, 560), label, font=f, fill="black", anchor="mm")
        sites = [(cx - 40, 140), (cx, 125), (cx + 40, 140), (cx - 55, 250), (cx + 50, 250), (cx - 20, 330), (cx + 30, 330), (cx - 10, 470)]
        for i, (sx, sy) in enumerate(sites):
            absent = (cx == 250 and i in (0, 3, 7)) or (cx == 650 and i in (3,))
            col = "#c1121f" if absent else "#2a9d8f"
            d.ellipse([sx - 14, sy - 14, sx + 14, sy + 14], fill=col)
    d.text((W / 2, 30), "10-g monofilament exam 2026-10-08: red = sensation ABSENT, green = present", font=f, fill="black", anchor="mm")
    d.text((W / 2, 600), "Left foot: 3 of 8 sites absent. Right foot: 1 of 8 sites absent.", font=f, fill="#c1121f", anchor="mm")
    p = IMG_TMP / "foot_monofilament.png"
    img.save(p)
    return p


def scanned_handwriting(lines: list[str], name: str, title: str) -> Path:
    """Render a scanned-looking handwritten page (image only, no text layer)."""
    W, H = 1700, 2200
    page = Image.new("L", (W, H), 246)
    d = ImageDraw.Draw(page)
    hand = _font("caveat.ttf", 50)
    hand2 = _font("reenie.ttf", 54)
    printed = _font("DejaVuSans.ttf", 30)
    # printed form header like a clinic template
    d.text((110, 90), "RIVERBEND FAMILY MEDICINE (fictional) - PROGRESS NOTE", font=printed, fill=40)
    d.text((110, 140), title, font=printed, fill=40)
    d.line([100, 190, W - 100, 190], fill=60, width=3)
    y = 250
    for i in range(30):
        d.line([100, y + i * 62 + 48, W - 100, y + i * 62 + 48], fill=200, width=2)
    for i, line in enumerate(lines):
        x = 120 + random.randint(-8, 8)
        font = hand if i % 3 else hand2
        d.text((x, y + i * 62 - 6 + random.randint(-4, 4)), line, font=font, fill=random.randint(15, 45))
    d.text((110, H - 110), FOOTER, font=printed, fill=110)
    # scanner artefacts: rotation, blur, speckle noise
    page = page.rotate(random.uniform(-1.4, 1.4), expand=False, fillcolor=235, resample=Image.BICUBIC)
    page = page.filter(ImageFilter.GaussianBlur(0.7))
    arr = np.array(page).astype(np.int16)
    arr += np.random.normal(0, 9, arr.shape).astype(np.int16)
    speck = np.random.rand(*arr.shape) < 0.0015
    arr[speck] = 30
    page = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    p = IMG_TMP / name
    page.save(p, dpi=(200, 200), quality=72)
    return p


# --------------------------------------------------------------------------- PDFs
def build_pdfs() -> list[str]:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=13.5)
    h2 = ss["Heading2"]
    h3 = ss["Heading3"]
    cap = ParagraphStyle("cap", parent=body, fontSize=8.5, textColor=colors.grey, italic=True)

    def footer(c, doc):
        c.saveState()
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.grey)
        c.drawString(0.75 * inch, 0.5 * inch, FOOTER)
        c.drawRightString(7.75 * inch, 0.5 * inch, f"Page {doc.page}")
        c.restoreState()

    def tbl(data, widths=None):
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#293241")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    out = []
    # ---- 1. Discharge summary: text + table + chart + a scanned handwritten page
    p = OUT / "01_discharge_summary_okafor_chf_copd.pdf"
    doc = SimpleDocTemplate(str(p), pagesize=letter, topMargin=0.7 * inch, bottomMargin=0.8 * inch)
    s = []
    s.append(Paragraph("Lakeside General Hospital (fictional) - Discharge Summary", ss["Title"]))
    s.append(tbl([["Patient", "MRN", "DOB", "Admitted", "Discharged", "Attending"],
                  ["James Testpatient-Okafor", "SYN-100487", "1949-11-02", "2026-09-14", "2026-09-19", "Dr. Priya Fakename, MD"]]))
    s.append(Spacer(1, 10))
    s.append(Paragraph("Reason for admission", h2))
    s.append(Paragraph(
        "76-year-old male with known chronic systolic (congestive) heart failure, ejection fraction 30% on echo from "
        "March 2026, and chronic obstructive pulmonary disease, presented with 4 days of progressive dyspnea, "
        "orthopnea, 3+ bilateral lower-extremity edema and a 4.5 kg weight gain. He also reported increased sputum "
        "production and wheeze. Initial BNP was 1,840 pg/mL. Chest X-ray showed bilateral pleural effusions and "
        "hyperinflation.", body))
    s.append(Paragraph("Hospital course", h2))
    s.append(Paragraph(
        "Acute on chronic systolic heart failure: treated with IV furosemide 40 mg twice daily, net negative 5.2 L "
        "over the stay; transitioned to oral furosemide 40 mg daily on day 4. Sacubitril/valsartan was continued and "
        "carvedilol was held for 48 hours then resumed at 6.25 mg twice daily. COPD exacerbation: treated with "
        "prednisone 40 mg daily for 5 days, nebulized ipratropium/albuterol and doxycycline 100 mg twice daily for 5 "
        "days. Oxygen saturation improved from 86% on room air at admission. See the handwritten nursing discharge "
        "addendum (scanned, final page) for discharge oxygen settings.", body))
    s.append(Paragraph("Vital signs and key labs", h3))
    s.append(tbl([["Measure", "Admission (9/14)", "Day 3 (9/16)", "Discharge (9/19)"],
                  ["Weight (kg)", "92.4", "89.1", "87.2"],
                  ["SpO2", "86% RA", "92% 2L NC", "see addendum"],
                  ["BNP (pg/mL)", "1,840", "980", "610"],
                  ["Creatinine (mg/dL)", "1.4", "1.6", "1.5"],
                  ["Potassium (mmol/L)", "4.1", "3.6", "4.0"]], [1.7 * inch, 1.6 * inch, 1.4 * inch, 1.6 * inch]))
    s.append(Spacer(1, 8))
    s.append(RLImage(str(chart_bnp()), width=5.6 * inch, height=3.0 * inch))
    s.append(Paragraph("Figure 1. BNP fell from 1,840 to 610 pg/mL over five days of diuresis.", cap))
    s.append(PageBreak())
    s.append(Paragraph("Discharge diagnoses", h2))
    s.append(tbl([["#", "Diagnosis", "ICD-10-CM", "MEAT evidence in this note"],
                  ["1", "Acute on chronic systolic (congestive) heart failure", "I50.23", "BNP trend, IV diuresis, daily weights plan"],
                  ["2", "COPD with (acute) exacerbation", "J44.1", "Steroids, nebulizers, antibiotics, SpO2 monitoring"],
                  ["3", "Essential hypertension", "I10", "BP monitored, on sacubitril/valsartan"],
                  ["4", "Long term (current) use of anticoagulants", "Z79.01", "Apixaban 5 mg BID continued for AF"],
                  ["5", "Paroxysmal atrial fibrillation", "I48.0", "Rate controlled, telemetry reviewed"]],
                 [0.3 * inch, 2.6 * inch, 0.9 * inch, 2.7 * inch]))
    s.append(Paragraph("Discharge medications", h2))
    s.append(tbl([["Medication", "Dose", "Frequency", "Change"],
                  ["Furosemide", "40 mg PO", "Daily", "NEW (was 20 mg)"],
                  ["Sacubitril/valsartan", "49/51 mg", "Twice daily", "Unchanged"],
                  ["Carvedilol", "6.25 mg", "Twice daily", "Resumed"],
                  ["Apixaban", "5 mg", "Twice daily", "Unchanged"],
                  ["Tiotropium inhaler", "18 mcg", "Daily", "Unchanged"],
                  ["Prednisone", "40 mg", "Daily", "Stop after 2026-09-20 (last of 5 days)"]]))
    s.append(Paragraph("Follow-up", h2))
    s.append(Paragraph(
        "Cardiology clinic within 7 days (heart failure transitional care). Pulmonology in 4 weeks. Basic metabolic "
        "panel in 1 week because of the increased diuretic dose. Patient instructed on a 2 g sodium diet and 1.5 L "
        "fluid restriction.", body))
    s.append(PageBreak())
    s.append(RLImage(str(scanned_handwriting([
        "Nursing discharge addendum  9/19/26  14:20",
        "Pt: J. Testpatient-Okafor   MRN SYN-100487",
        "SpO2 at discharge 91% on 2 L/min nasal cannula.",
        "Ambulated 50 ft, SpO2 dropped to 88% -> back to 91% rest.",
        "Home O2 arranged: 2 L/min continuous, concentrator",
        "delivered by MedSupply (fictional) on 9/19.",
        "Teach-back done: daily weights every morning.",
        "Call cardiology if weight up > 1 kg in a day",
        "  or > 2 kg in a week.",
        "Inhaler technique reviewed, spacer given.",
        "Wife (caregiver) present for teaching.",
        "       - R. Nurseperson, RN",
    ], "discharge_addendum_scan.jpg", "Nursing addendum (scanned)")), width=7.0 * inch, height=9.0 * inch))
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    out.append(p.name)

    # ---- 2. Fully scanned handwritten progress note (no text layer at all)
    p = OUT / "02_handwritten_progress_note_mockwell.pdf"
    page_img = scanned_handwriting([
        "Date: 10/02/2026   Pt: Linda Mockwell   DOB 07/22/1971",
        "MRN SYN-100912     F/U depression + weight",
        "S: mood 'low most days', poor sleep, low energy.",
        "   denies SI/HI. 2nd episode (1st in 2019).",
        "O: PHQ-9 = 16 (was 11 in July). Wt 112.5 kg,",
        "   Ht 165 cm, BMI 41.3. BP 138/86.",
        "A: 1) Major depressive disorder, recurrent,",
        "      moderate (F33.1) - worsening",
        "   2) Morbid obesity, BMI 40-44.9 (E66.01, Z68.41)",
        "P: increase sertraline 100 mg -> 150 mg daily",
        "   refer to behavioral health (CBT)",
        "   referral bariatric surgery consult",
        "   recheck PHQ-9 in 4 weeks",
        "          Dr. A. Notreal, DO",
    ], "mockwell_scan.jpg", "Handwritten progress note (scanned)")
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=letter)
    c.drawImage(str(page_img), 0.3 * inch, 0.3 * inch, width=7.9 * inch, height=10.4 * inch)
    c.showPage()
    c.save()
    out.append(p.name)

    # ---- 3. Long text-only guideline (tests chunking of long docs, section headers)
    p = OUT / "03_risk_adjustment_documentation_guideline.pdf"
    doc = SimpleDocTemplate(str(p), pagesize=letter, topMargin=0.7 * inch, bottomMargin=0.8 * inch)
    s = [Paragraph("Risk Adjustment Documentation and Coding Guideline (mock, v2026.2)", ss["Title"]),
         Paragraph("Internal training reference for a fictional Medicare Advantage coding team. Written for testing a "
                   "retrieval system. It paraphrases common industry practice and is not official CMS guidance.", body)]
    sections = [
        ("1. Purpose and scope", [
            "This guideline describes how coders should validate diagnoses documented in outpatient and inpatient "
            "encounters before they are submitted for risk adjustment. It applies to all retrospective chart reviews "
            "and to prospective pre-visit documentation reviews.",
            "Coders must code only what is documented by an acceptable provider during a face-to-face or approved "
            "telehealth (audio and video) encounter. Diagnoses that appear only on a problem list, a superbill or a "
            "diagnostic radiology report are not acceptable on their own."]),
        ("2. The MEAT rule", [
            "Each submitted diagnosis must be supported by at least one MEAT element in the same note: Monitor (signs, "
            "symptoms, disease progression or regression), Evaluate (test results, medication effectiveness, response "
            "to treatment), Assess/Address (ordering tests, discussion, review of records, counseling) or Treat "
            "(medications, therapies, referrals, other modalities).",
            "A diagnosis listed in the assessment with no supporting MEAT element is treated as a documentation gap. "
            "The coder must not submit it, and should raise a provider query instead.",
            "Example: 'CHF - stable' alone is insufficient. 'CHF - stable on carvedilol 6.25 mg BID, no edema, "
            "continue current dose' satisfies Monitor, Evaluate and Treat."]),
        ("3. Specificity rules for common chronic conditions", [
            "Diabetes mellitus: always code to the highest specificity. When the provider links diabetes and chronic "
            "kidney disease (for example 'diabetic CKD' or 'CKD due to type 2 diabetes'), code E11.22 (type 2 "
            "diabetes mellitus with diabetic chronic kidney disease) and add a code from N18.1-N18.6 for the CKD "
            "stage. Many coding conventions presume the link between diabetes and CKD; coders should still confirm the "
            "provider has documented the stage.",
            "Use E11.65 (type 2 diabetes with hyperglycemia) only when the provider documents poorly controlled, "
            "uncontrolled or out-of-control diabetes, or hyperglycemia. Do not infer it from a lab value alone.",
            "Long-term insulin use is captured with Z79.4 when insulin is a current medication.",
            "Heart failure: code the type and acuity when documented (I50.2x systolic, I50.3x diastolic, I50.4x "
            "combined). I50.9 is used only when the type is not documented, and should trigger a query.",
            "Major depressive disorder: code the episode (single F32.x or recurrent F33.x) and the severity. "
            "'Depression' alone maps to F32.A and carries less weight; query for specificity.",
            "Morbid (severe) obesity E66.01 should be paired with the BMI Z-code (Z68.41 for BMI 40.0-44.9) when the "
            "BMI is documented by a clinician; BMI may be documented by other clinicians, but the obesity diagnosis "
            "must come from the treating provider."]),
        ("4. Signature and credential requirements", [
            "Every note must carry a legible provider signature with credentials (MD, DO, NP, PA and similar). "
            "Electronic signatures must include the date. Unsigned notes are not acceptable for submission and must be "
            "returned to the provider for attestation within 30 days.",
            "Scanned handwritten notes are acceptable if legible and signed. If a coder cannot read a diagnosis with "
            "confidence, the diagnosis must not be submitted."]),
        ("5. History-of and resolved conditions", [
            "Conditions described as 'history of' that are resolved (for example a cancer with no current treatment) "
            "must not be coded as active. Use the personal history Z-codes instead.",
            "Amputation status, ostomy status and transplant status are coded whenever documented, because they "
            "remain clinically relevant."]),
        ("6. Human review and escalation", [
            "AI-suggested codes are suggestions only. A certified coder (CRC or CPC) must accept, edit or reject every "
            "suggestion, and a second-level reviewer audits a 10% random sample each week.",
            "Any suggestion with low model confidence, missing MEAT evidence or a conflict between the note and the "
            "problem list must be routed to the manual review queue.",
            "Records must be retained for at least 10 years to support RADV audits."]),
        ("7. Turnaround targets", [
            "Retrospective review: 95% of charts coded within 5 business days of receipt. Provider queries: response "
            "expected within 10 business days; unanswered queries are escalated to the medical director."]),
    ]
    for title, paras in sections:
        s.append(Paragraph(title, h2))
        for t in paras:
            s.append(Paragraph(t, body))
            s.append(Spacer(1, 4))
    s.append(Paragraph("Appendix A. Quick reference", h2))
    s.append(tbl([["Condition", "Preferred code(s)", "Query trigger"],
                  ["T2DM with CKD", "E11.22 + N18.x", "CKD stage missing"],
                  ["T2DM with hyperglycemia", "E11.65", "Only a lab value, no provider statement"],
                  ["Systolic HF, acute on chronic", "I50.23", "Type or acuity missing"],
                  ["MDD recurrent moderate", "F33.1", "Severity missing"],
                  ["Morbid obesity, BMI 40-44.9", "E66.01 + Z68.41", "BMI missing"]]))
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    out.append(p.name)
    return out


# --------------------------------------------------------------------------- DOCX
def build_docx() -> list[str]:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    def add_table(doc, rows, style="Light Grid Accent 1"):
        t = doc.add_table(rows=len(rows), cols=len(rows[0]))
        try:
            t.style = style
        except Exception:
            t.style = "Table Grid"
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                t.cell(i, j).text = str(v)
        return t

    def footer(doc):
        fp = doc.sections[0].footer.paragraphs[0]
        fp.text = FOOTER
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fp.runs[0].font.size = Pt(8)
        fp.runs[0].font.color.rgb = RGBColor(0x80, 0x80, 0x80)

    out = []
    # ---- 4. Clinic note: T2DM + CKD4, tables, 2 images
    d = Document()
    footer(d)
    d.add_heading("Endocrinology Clinic Note (fictional clinic)", 0)
    add_table(d, [["Patient", "MRN", "DOB", "Visit date", "Provider"],
                  ["Maria Synthetic-Alvarez", "SYN-100231", "1956-03-14", "2026-10-08", "Dr. Samuel Imaginary, MD (Endocrinology)"]])
    d.add_heading("Chief complaint", 1)
    d.add_paragraph("Follow-up of type 2 diabetes and chronic kidney disease; reports fasting glucose readings between "
                    "190 and 260 mg/dL over the past month and two episodes of hypoglycemia (glucose 58 and 62 mg/dL) "
                    "overnight.")
    d.add_heading("History of present illness", 1)
    d.add_paragraph("70-year-old woman with type 2 diabetes for 18 years, on basal insulin since 2022, with diabetic "
                    "chronic kidney disease that progressed from stage 3b to stage 4 over the past year. Also has "
                    "essential hypertension and diabetic peripheral neuropathy. She performs fingerstick checks 4 times "
                    "daily and is asking about a continuous glucose monitor.")
    d.add_heading("Recent labs", 1)
    add_table(d, [["Test", "2026-06-11", "2026-09-30", "Reference"],
                  ["HbA1c (%)", "8.7", "8.9", "< 7.0 goal"],
                  ["eGFR (mL/min/1.73m2)", "26", "24", ">= 60"],
                  ["Creatinine (mg/dL)", "1.95", "2.08", "0.5-1.1"],
                  ["Urine albumin/creatinine (mg/g)", "410", "465", "< 30"],
                  ["Potassium (mmol/L)", "5.0", "5.2", "3.5-5.1"]])
    d.add_paragraph()
    d.add_picture(str(chart_egfr()), width=Inches(5.8))
    c = d.add_paragraph("Figure 1. eGFR has declined from 38 to 24 over 15 months, now in the CKD stage 4 range.")
    c.runs[0].italic = True
    d.add_heading("Examination", 1)
    d.add_paragraph("BP 146/84, HR 78, weight 81.3 kg. No edema. Monofilament exam shows reduced sensation, "
                    "worse on the left (see Figure 2). Pedal pulses palpable. No ulcers.")
    d.add_picture(str(diagram_foot_exam()), width=Inches(5.2))
    c = d.add_paragraph("Figure 2. Monofilament exam map, 2026-10-08.")
    c.runs[0].italic = True
    d.add_heading("Assessment and plan (with MEAT)", 1)
    for title, text in [
        ("1. Type 2 diabetes mellitus with diabetic chronic kidney disease, poorly controlled (E11.22, E11.65)",
         "Monitor: HbA1c rising 8.7 -> 8.9, fasting readings 190-260. Evaluate: nocturnal hypoglycemia x2 on current "
         "regimen. Treat: reduce insulin glargine from 30 to 26 units at bedtime, add insulin lispro 4 units with the "
         "largest meal. Stop glipizide because of hypoglycemia risk with eGFR 24. Prescribe a continuous glucose "
         "monitor (see CGM policy criteria) - patient is on multiple daily insulin injections and has documented "
         "hypoglycemia."),
        ("2. Chronic kidney disease, stage 4 (N18.4)",
         "Monitor: eGFR 24, UACR 465. Assess: progression from stage 3b. Treat: continue losartan 50 mg; potassium "
         "5.2 so no dose increase; refer to nephrology for CKD 4 co-management and renal replacement planning."),
        ("3. Diabetic peripheral neuropathy (E11.42)",
         "Evaluate: monofilament loss at 4 of 16 sites. Treat: podiatry referral, daily foot inspection education."),
        ("4. Essential hypertension (I10)",
         "Monitor: BP 146/84 above goal of < 130/80. Treat: add amlodipine 5 mg daily."),
        ("5. Long-term (current) use of insulin (Z79.4)", "On basal-bolus insulin as above."),
    ]:
        p = d.add_paragraph()
        r = p.add_run(title)
        r.bold = True
        d.add_paragraph(text)
    d.add_heading("Medication list after this visit", 1)
    add_table(d, [["Medication", "Dose", "Status"],
                  ["Insulin glargine", "26 units at bedtime", "Changed (was 30)"],
                  ["Insulin lispro", "4 units with largest meal", "New"],
                  ["Glipizide", "-", "Stopped"],
                  ["Losartan", "50 mg daily", "Continued"],
                  ["Amlodipine", "5 mg daily", "New"],
                  ["Atorvastatin", "40 mg daily", "Continued"]])
    d.add_paragraph("Follow-up in 3 months with HbA1c and BMP. Electronically signed by Samuel Imaginary, MD on "
                    "2026-10-08 16:42.")
    p = OUT / "04_clinic_note_alvarez_t2dm_ckd.docx"
    d.save(p)
    out.append(p.name)

    # ---- 5. Payer policy: CGM coverage
    d = Document()
    footer(d)
    d.add_heading("Northwind Health Plan (fictional) - Medical Policy MP-CGM-014", 0)
    d.add_paragraph("Continuous Glucose Monitors (CGM) - Coverage Criteria. Effective date: 2026-01-01. "
                    "Last reviewed: 2026-07-15. Line of business: Medicare Advantage.")
    d.add_heading("1. Coverage statement", 1)
    d.add_paragraph("Northwind Health Plan covers a therapeutic continuous glucose monitor and its supplies as durable "
                    "medical equipment when ALL of the criteria in section 2 are met and documented in the medical "
                    "record within 6 months before the order.")
    d.add_heading("2. Initial coverage criteria", 1)
    for t in [
        "The member has a diagnosis of diabetes mellitus (type 1, type 2 or other).",
        "The member is treated with insulin (any number of daily injections or an insulin pump), OR has a documented "
        "history of problematic hypoglycemia: recurrent level 2 events (glucose below 54 mg/dL) despite medication "
        "adjustment, or at least one level 3 event requiring third-party help.",
        "The ordering practitioner had an in-person or approved telehealth visit with the member within 6 months "
        "before the order to evaluate glycemic control and confirm the criteria above.",
        "The CGM is prescribed in line with its FDA indications for use.",
    ]:
        d.add_paragraph(t, style="List Number")
    d.add_heading("3. Continued coverage", 1)
    d.add_paragraph("Every 6 months the treating practitioner must document a visit confirming the member is using the "
                    "device and that the CGM data is being used to adjust therapy. Lack of a follow-up visit within "
                    "6 months makes supplies non-covered until a visit occurs.")
    d.add_heading("4. Documentation checklist for prior authorization", 1)
    add_table(d, [["Item", "Required?", "Accepted evidence"],
                  ["Diabetes diagnosis with ICD-10 code", "Yes", "Signed progress note"],
                  ["Insulin treatment OR hypoglycemia history", "Yes", "Medication list or documented glucose < 54 mg/dL events"],
                  ["Visit within 6 months", "Yes", "Dated, signed note (in-person or audio-video telehealth)"],
                  ["Fingerstick log", "No (since 2023 revision)", "Not required"],
                  ["Endocrinologist order", "No", "Any treating practitioner may order"]])
    d.add_heading("5. Exclusions", 1)
    d.add_paragraph("Non-therapeutic (adjunctive) CGMs used only to supplement fingerstick testing; replacement of a "
                    "functioning device within its 4-year reasonable useful lifetime; CGM for members without "
                    "diabetes (for example wellness or athletic monitoring).")
    d.add_heading("6. Coding", 1)
    add_table(d, [["Code", "Description"],
                  ["E10.x / E11.x / E13.x", "Diabetes mellitus diagnosis codes (any)"],
                  ["Z79.4", "Long-term (current) use of insulin"],
                  ["E16.2", "Hypoglycemia, unspecified - supports hypoglycemia history"],
                  ["A9276-A9278 (HCPCS)", "CGM sensor, transmitter, receiver supplies"]])
    d.add_paragraph("Policy owner: Utilization Management Committee (fictional). This document is a mock policy for "
                    "software testing and does not describe any real health plan.")
    p = OUT / "05_payer_policy_cgm_coverage_northwind.docx"
    d.save(p)
    out.append(p.name)
    return out


# --------------------------------------------------------------------------- XLSX
def build_xlsx() -> list[str]:
    from openpyxl import Workbook
    from openpyxl.chart import LineChart, Reference
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    hdr_fill = PatternFill("solid", fgColor="293241")
    hdr_font = Font(color="FFFFFF", bold=True)

    def header(ws, cols):
        ws.append(cols)
        for c in ws[1]:
            c.fill, c.font = hdr_fill, hdr_font
            c.alignment = Alignment(wrap_text=True)

    ws = wb.active
    ws.title = "Lab_Results"
    header(ws, ["Collected", "MRN", "Patient", "Test", "Value", "Unit", "Reference range", "Flag"])
    rows = [
        ("2026-06-11", "SYN-100231", "Maria Synthetic-Alvarez", "HbA1c", 8.7, "%", "< 5.7", "H"),
        ("2026-09-30", "SYN-100231", "Maria Synthetic-Alvarez", "HbA1c", 8.9, "%", "< 5.7", "H"),
        ("2026-06-11", "SYN-100231", "Maria Synthetic-Alvarez", "eGFR", 26, "mL/min/1.73m2", ">= 60", "L"),
        ("2026-09-30", "SYN-100231", "Maria Synthetic-Alvarez", "eGFR", 24, "mL/min/1.73m2", ">= 60", "L"),
        ("2026-09-30", "SYN-100231", "Maria Synthetic-Alvarez", "Potassium", 5.2, "mmol/L", "3.5-5.1", "H"),
        ("2026-09-30", "SYN-100231", "Maria Synthetic-Alvarez", "UACR", 465, "mg/g", "< 30", "H"),
        ("2026-09-14", "SYN-100487", "James Testpatient-Okafor", "BNP", 1840, "pg/mL", "< 100", "H"),
        ("2026-09-19", "SYN-100487", "James Testpatient-Okafor", "BNP", 610, "pg/mL", "< 100", "H"),
        ("2026-09-19", "SYN-100487", "James Testpatient-Okafor", "Creatinine", 1.5, "mg/dL", "0.7-1.3", "H"),
        ("2026-09-26", "SYN-100487", "James Testpatient-Okafor", "Potassium", 3.4, "mmol/L", "3.5-5.1", "L"),
        ("2026-10-02", "SYN-100912", "Linda Mockwell", "TSH", 2.1, "mIU/L", "0.4-4.0", ""),
        ("2026-10-02", "SYN-100912", "Linda Mockwell", "HbA1c", 5.9, "%", "< 5.7", "H"),
        ("2026-10-02", "SYN-100912", "Linda Mockwell", "LDL cholesterol", 142, "mg/dL", "< 100", "H"),
    ]
    for r in rows:
        ws.append(r)
    for col, w in zip("ABCDEFGH", [12, 12, 26, 16, 8, 15, 16, 6]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    img = XLImage(str(chart_hba1c()))
    img.width, img.height = 500, 280
    ws.add_image(img, "J2")

    ws2 = wb.create_sheet("HbA1c_Trend")
    header(ws2, ["Month", "HbA1c % (SYN-100231)"])
    for m, v in zip(["2025-07", "2025-10", "2026-01", "2026-04", "2026-07", "2026-10"], [7.6, 8.1, 8.4, 8.2, 8.7, 8.9]):
        ws2.append([m, v])
    ch = LineChart()
    ch.title, ch.y_axis.title = "HbA1c trend", "%"
    ch.add_data(Reference(ws2, min_col=2, min_row=1, max_row=7), titles_from_data=True)
    ch.set_categories(Reference(ws2, min_col=1, min_row=2, max_row=7))
    ws2.add_chart(ch, "D2")

    ws3 = wb.create_sheet("ICD10_Reference")
    header(ws3, ["ICD-10-CM", "Description", "Mock risk group", "Mock coefficient", "Notes"])
    for r in [
        ("E11.22", "Type 2 diabetes mellitus with diabetic chronic kidney disease", "DM-COMPLICATED", 0.166, "Pair with N18.x stage code"),
        ("E11.65", "Type 2 diabetes mellitus with hyperglycemia", "DM-COMPLICATED", 0.166, "Needs provider statement, not lab only"),
        ("E11.42", "Type 2 diabetes mellitus with diabetic polyneuropathy", "DM-COMPLICATED", 0.166, "Same group as E11.22 - counts once"),
        ("E11.9", "Type 2 diabetes mellitus without complications", "DM-SIMPLE", 0.105, "Query if complications documented"),
        ("N18.4", "Chronic kidney disease, stage 4 (severe)", "CKD-4", 0.514, ""),
        ("N18.30", "Chronic kidney disease, stage 3 unspecified", "CKD-3", 0.127, ""),
        ("I50.23", "Acute on chronic systolic (congestive) heart failure", "HF", 0.360, ""),
        ("I50.9", "Heart failure, unspecified", "HF", 0.360, "Query for type and acuity"),
        ("J44.1", "COPD with (acute) exacerbation", "COPD", 0.319, ""),
        ("I48.0", "Paroxysmal atrial fibrillation", "ARRHYTHMIA", 0.299, ""),
        ("F33.1", "Major depressive disorder, recurrent, moderate", "MDD", 0.299, ""),
        ("E66.01", "Morbid (severe) obesity due to excess calories", "MORBID-OBESITY", 0.186, "Pair with Z68.41+"),
        ("Z68.41", "BMI 40.0-44.9, adult", "MORBID-OBESITY", 0.0, "Supporting code only"),
        ("I10", "Essential (primary) hypertension", "NONE", 0.0, "No risk weight in this mock model"),
        ("Z79.4", "Long term (current) use of insulin", "NONE", 0.0, ""),
    ]:
        ws3.append(r)
    ws3.append([])
    ws3.append(["NOTE", "Risk groups and coefficients are INVENTED for software testing. They are not CMS-HCC values."])
    for col, w in zip("ABCDE", [11, 58, 18, 16, 40]):
        ws3.column_dimensions[col].width = w

    ws4 = wb.create_sheet("Medications")
    header(ws4, ["MRN", "Medication", "Dose", "Frequency", "Start", "Prescriber"])
    for r in [
        ("SYN-100231", "Insulin glargine", "26 units", "Bedtime", "2022-04-01", "Dr. S. Imaginary"),
        ("SYN-100231", "Insulin lispro", "4 units", "With largest meal", "2026-10-08", "Dr. S. Imaginary"),
        ("SYN-100231", "Losartan", "50 mg", "Daily", "2020-02-11", "Dr. S. Imaginary"),
        ("SYN-100487", "Furosemide", "40 mg", "Daily", "2026-09-19", "Dr. P. Fakename"),
        ("SYN-100487", "Apixaban", "5 mg", "BID", "2024-05-02", "Dr. P. Fakename"),
        ("SYN-100912", "Sertraline", "150 mg", "Daily", "2026-10-02", "Dr. A. Notreal"),
    ]:
        ws4.append(r)
    ws.cell(row=len(rows) + 3, column=1, value=FOOTER).font = Font(italic=True, color="808080")
    p = OUT / "06_lab_results_and_code_reference.xlsx"
    wb.save(p)
    return [p.name]


# --------------------------------------------------------------------------- PPTX
def build_pptx() -> list[str]:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    title_l, content_l, blank_l, title_only = prs.slide_layouts[0], prs.slide_layouts[1], prs.slide_layouts[6], prs.slide_layouts[5]

    def foot(slide):
        tb = slide.shapes.add_textbox(Inches(0.4), Inches(7.0), Inches(12.5), Inches(0.4))
        tb.text_frame.text = FOOTER
        r = tb.text_frame.paragraphs[0].runs[0]
        r.font.size, r.font.color.rgb = Pt(10), RGBColor(0x80, 0x80, 0x80)

    def notes(slide, text):
        slide.notes_slide.notes_text_frame.text = text

    s = prs.slides.add_slide(title_l)
    s.shapes.title.text = "Risk Adjustment Coding Essentials: MEAT, Specificity and RADV"
    s.placeholders[1].text = "Coder onboarding module 3 - fictional training deck - November 2026"
    foot(s)
    notes(s, "Presenter: Coding Quality Lead. Module takes 45 minutes. Quiz at the end; pass mark is 80%.")

    s = prs.slides.add_slide(content_l)
    s.shapes.title.text = "MEAT: every diagnosis needs evidence"
    tf = s.placeholders[1].text_frame
    tf.text = "Monitor - signs, symptoms, progression or regression"
    for t in ["Evaluate - test results, response to treatment", "Assess / Address - discussion, ordering tests, counseling",
              "Treat - medications, therapies, referrals", "At least ONE element, in the SAME note, by an acceptable provider"]:
        tf.add_paragraph().text = t
    foot(s)
    notes(s, "Common trap: the assessment says 'COPD' but nothing else in the note mentions it. That is not supported. "
             "Raise a provider query rather than submitting.")

    s = prs.slides.add_slide(title_only)
    s.shapes.title.text = "Acceptable vs not acceptable sources"
    data = [["Source", "Acceptable alone?", "Why"],
            ["Face-to-face visit note, signed", "Yes", "Acceptable provider + encounter"],
            ["Audio-video telehealth note", "Yes", "Treated as face-to-face"],
            ["Audio-only phone call", "No", "Not an approved telehealth modality in this program"],
            ["Problem list only", "No", "No MEAT evidence"],
            ["Diagnostic radiology report", "No", "Radiologist is not the treating provider"],
            ["Unsigned note", "No", "Return for attestation within 30 days"]]
    tbl = s.shapes.add_table(len(data), 3, Inches(0.6), Inches(1.6), Inches(12.1), Inches(4.6)).table
    for i, r in enumerate(data):
        for j, v in enumerate(r):
            tbl.cell(i, j).text = v
            tbl.cell(i, j).text_frame.paragraphs[0].runs[0].font.size = Pt(16)
    foot(s)

    s = prs.slides.add_slide(title_only)
    s.shapes.title.text = "RADV audit workflow"
    s.shapes.add_picture(str(diagram_radv()), Inches(0.5), Inches(1.6), width=Inches(12.3))
    foot(s)
    notes(s, "Stress step 3: a human certified coder validates MEAT and the signature before anything is submitted. "
             "The plan may submit up to 5 medical records per audited HCC. Keep records for 10 years.")

    s = prs.slides.add_slide(title_only)
    s.shapes.title.text = "Q3 2026 audit: where documentation fails"
    s.shapes.add_picture(str(chart_gaps()), Inches(1.2), Inches(1.5), width=Inches(10.8))
    foot(s)
    notes(s, "Missing MEAT evidence was the top finding with 42 of 112. Target for Q4 is to halve unsigned notes "
             "(27 findings) by enabling e-signature reminders.")

    s = prs.slides.add_slide(content_l)
    s.shapes.title.text = "Specificity quick wins"
    tf = s.placeholders[1].text_frame
    tf.text = "Diabetes + CKD documented together -> E11.22 plus the N18.x stage"
    for t in ["'Uncontrolled' diabetes -> E11.65 only with a provider statement",
              "Heart failure -> document type (systolic/diastolic) and acuity",
              "Depression -> episode (single/recurrent) and severity",
              "Morbid obesity -> E66.01 plus BMI Z68.4x"]:
        tf.add_paragraph().text = t
    foot(s)
    notes(s, "Quiz question: a note says 'DM2 with CKD stage 4, A1c 8.9, adjust insulin'. Correct codes: E11.22 and "
             "N18.4, plus Z79.4 for insulin.")
    p = OUT / "07_coding_training_meat_radv.pptx"
    prs.save(p)
    return [p.name]


if __name__ == "__main__":
    ensure_handwriting_fonts()
    made = build_pdfs() + build_docx() + build_xlsx() + build_pptx()
    for m in made:
        print("wrote", OUT / m)
    shutil_rm = __import__("shutil").rmtree
    shutil_rm(IMG_TMP, ignore_errors=True)
