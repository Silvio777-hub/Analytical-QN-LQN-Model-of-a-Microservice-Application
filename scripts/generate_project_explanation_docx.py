"""Render the maintained Markdown project guide as a local Word document."""

from pathlib import Path
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "Complete_Project_Explanation.md"
OUTPUT = ROOT / "docs" / "Complete_Project_Explanation.docx"
FIGURES = ROOT / "results" / "figures"
LOCAL_FIGURE = re.compile(r"^Local figure: `([^`]+)`$")


def add_field(paragraph, instruction):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    text = OxmlElement("w:instrText")
    text.set(qn("xml:space"), "preserve")
    text.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    result = OxmlElement("w:t")
    result.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, text, separate, result, end))


def add_page_number(section):
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("Complete Project Explanation  |  Page ")
    add_field(footer, "PAGE")


def add_toc(document):
    document.add_heading("Table of Contents", level=1)
    paragraph = document.add_paragraph()
    add_field(paragraph, 'TOC \\o "1-3" \\h \\z \\u')
    document.add_page_break()


def add_markdown_line(document, line):
    stripped = line.strip()
    if not stripped:
        return
    if stripped.startswith("```"):
        return

    heading = re.match(r"^(#{1,6})\s+(.+)$", stripped)
    if heading:
        level = len(heading.group(1))
        if level >= 2:
            document.add_page_break()
        document.add_heading(heading.group(2).replace("`", ""), level=min(level, 4))
        return

    figure = LOCAL_FIGURE.match(stripped)
    if figure:
        relative = figure.group(1)
        path = ROOT / Path(relative.replace("/", "\\"))
        if path.is_file():
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.add_run().add_picture(str(path), width=Inches(6.0))
            caption = document.add_paragraph(f"Local generated image: {relative}")
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in caption.runs:
                run.italic = True
                run.font.size = Pt(9)
        else:
            paragraph = document.add_paragraph(f"Local figure not currently generated: {relative}")
            paragraph.italic = True
        return

    if stripped.startswith("|") and stripped.endswith("|"):
        paragraph = document.add_paragraph()
        paragraph.style = "No Spacing"
        paragraph.add_run(stripped.replace("|", "  |  "))
        return

    if stripped.startswith("- ") or stripped.startswith("* "):
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.add_run(stripped[2:])
        return

    numbered = re.match(r"^\d+\.\s+(.+)$", stripped)
    if numbered:
        paragraph = document.add_paragraph(style="List Number")
        paragraph.add_run(numbered.group(1))
        return

    if stripped.startswith("```"):
        return

    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
    cleaned = cleaned.replace("`", "")
    paragraph = document.add_paragraph(cleaned)
    paragraph.paragraph_format.space_after = Pt(6)


def main():
    if not SOURCE.is_file():
        raise FileNotFoundError(f"Markdown guide not found: {SOURCE}")

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)
    add_page_number(section)

    normal = document.styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(10)
    normal.font.color.rgb = RGBColor(35, 45, 55)
    for style_name, size in (("Title", 24), ("Heading 1", 17), ("Heading 2", 14), ("Heading 3", 11)):
        style = document.styles[style_name]
        style.font.name = "Aptos Display"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(10, 37, 64)

    add_toc(document)
    in_code = False
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            if in_code:
                continue
            continue
        if in_code:
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.25)
            run = paragraph.add_run(line)
            run.font.name = "Consolas"
            run.font.size = Pt(8)
            continue
        add_markdown_line(document, line)

    document.core_properties.title = "Complete Project Explanation"
    document.core_properties.subject = "Analytical Queueing Network Model of Google Online Boutique"
    document.save(OUTPUT)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
