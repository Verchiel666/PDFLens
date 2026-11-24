from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def create_sample(destination: str | Path) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(destination), pagesize=A4)
    pdf.setTitle("PDFLens interoperability fixture")
    width, height = A4
    chapters = (
        ("Opening and rendering", "This page verifies opening, rendering and page navigation."),
        ("Search and outline", "A needle appears here. A second NEEDLE verifies case-insensitive counting."),
        ("Annotations and forms", "The sidebar exposes annotations and AcroForm widget values read-only."),
    )
    for index, (title, body) in enumerate(chapters, start=1):
        key = f"chapter-{index}"
        pdf.bookmarkPage(key)
        pdf.addOutlineEntry(f"Chapter {index}: {title}", key, level=0)
        pdf.setFont("Helvetica-Bold", 18)
        pdf.drawString(72, height - 90, f"Chapter {index}: {title}")
        pdf.setFont("Helvetica", 12)
        pdf.drawString(72, height - 130, body)
        pdf.drawString(72, 72, f"PDFLens fixture - page {index} of 3")
        if index == 2:
            pdf.textAnnotation("Search annotation fixture", Rect=(450, 700, 500, 750))
        if index == 3:
            pdf.acroForm.textfield(
                name="customer",
                tooltip="Customer name",
                value="Example customer",
                x=72,
                y=height - 210,
                width=240,
                height=28,
                fontName="Helvetica",
                fontSize=12,
                borderWidth=1,
                forceBorder=True,
            )
            pdf.textAnnotation("Annotation viewing fixture", Rect=(450, 650, 500, 700))
        pdf.showPage()
    pdf.save()
    return destination


if __name__ == "__main__":
    output = create_sample(Path(__file__).parent / "fixtures" / "sample.pdf")
    print(output)
