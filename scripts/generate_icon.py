from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
RESOURCE_DIR = ROOT / "resources"


def make_icon(size: int = 1024) -> Image.Image:
    """Draw an original Scan Studio icon; no third-party logo or stock artwork."""
    scale = size / 512
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def box(coords):
        return tuple(round(value * scale) for value in coords)

    # Rounded dark-blue tile and its subtle inset edge.
    draw.rounded_rectangle(box((12, 12, 500, 500)), radius=round(112 * scale),
                           fill=(17, 48, 72, 255))
    draw.rounded_rectangle(box((20, 20, 492, 492)), radius=round(104 * scale),
                           outline=(61, 103, 130, 110), width=max(1, round(3 * scale)))

    # Paper with a folded upper-right corner.
    draw.polygon([box((145, 65)), box((302, 65)), box((367, 130)),
                  box((367, 342)), box((145, 342))],
                 fill=(244, 248, 252, 255))
    draw.polygon([box((302, 65)), box((302, 130)), box((367, 130))],
                 fill=(216, 231, 241, 255))
    draw.line([box((302, 65)), box((302, 130)), box((367, 130))],
              fill=(184, 204, 217, 255), width=max(1, round(5 * scale)), joint="curve")

    # Simple lines on the page.
    for coords in ((184, 173, 318, 186), (184, 212, 289, 225), (184, 251, 303, 264)):
        draw.rounded_rectangle(box(coords), radius=round(7 * scale),
                               fill=(156, 181, 198, 255))

    # Scanner body and upper surface.
    draw.rounded_rectangle(box((69, 304, 443, 440)), radius=round(36 * scale),
                           fill=(232, 241, 247, 255))
    draw.rounded_rectangle(box((69, 304, 443, 365)), radius=round(32 * scale),
                           fill=(175, 197, 212, 255))
    draw.rectangle(box((69, 338, 443, 365)), fill=(175, 197, 212, 255))

    # Cyan scan beam with a soft translucent glow.
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.rounded_rectangle(box((80, 349, 432, 365)), radius=round(8 * scale),
                                fill=(54, 209, 207, 90))
    glow = glow.filter(__import__("PIL.ImageFilter", fromlist=["GaussianBlur"]).GaussianBlur(
        radius=max(1, round(12 * scale))
    ))
    image.alpha_composite(glow)
    draw = ImageDraw.Draw(image)
    draw.line([box((82, 357)), box((430, 357))],
              fill=(54, 209, 207, 255), width=max(2, round(9 * scale)))
    draw.ellipse(box((377, 319, 393, 335)), fill=(32, 183, 183, 255))
    draw.rounded_rectangle(box((181, 395, 331, 412)), radius=round(9 * scale),
                           fill=(39, 75, 100, 115))
    draw.rounded_rectangle(box((181, 448, 331, 458)), radius=round(5 * scale),
                           fill=(54, 209, 207, 255))
    return image


def main() -> None:
    RESOURCE_DIR.mkdir(parents=True, exist_ok=True)
    icon = make_icon()
    icon.save(RESOURCE_DIR / "scanstudio.png", format="PNG", optimize=True)
    icon.save(
        RESOURCE_DIR / "scanstudio.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("Created original Scan Studio PNG and Windows ICO icons.")


if __name__ == "__main__":
    main()
