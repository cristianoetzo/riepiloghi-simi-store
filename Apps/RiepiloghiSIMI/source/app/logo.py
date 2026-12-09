"""Logo aziendale: validazione e normalizzazione dell'immagine caricata."""
import io

MAX_BYTE = 2 * 1024 * 1024
MAX_PIXEL = 16_000_000                   # limite contro immagini «bomba» (decompressione)
FORMATI = {"PNG", "JPEG", "WEBP"}        # niente SVG (può contenere script) né GIF animate
DIM_MAX = (800, 300)                     # il logo salvato non supera questa dimensione


class ErroreLogo(ValueError):
    """Problema nel logo caricato, con un messaggio leggibile dall'utente."""


def prepara_logo(contenuto: bytes) -> bytes:
    """Valida l'immagine e la ricodifica in PNG (trasparenza mantenuta, metadati e EXIF tolti,
    contenuto accessorio scartato). Restituisce i byte del PNG."""
    from PIL import Image, UnidentifiedImageError
    if not contenuto:
        raise ErroreLogo("Seleziona un'immagine.")
    if len(contenuto) > MAX_BYTE:
        raise ErroreLogo(f"Immagine troppo grande (massimo {MAX_BYTE // 1024 // 1024} MB).")
    try:
        img = Image.open(io.BytesIO(contenuto))
        formato, (larghezza, altezza) = img.format, img.size
        if formato not in FORMATI:
            raise ErroreLogo("Formato non supportato: usa un file PNG, JPEG o WEBP.")
        if larghezza * altezza > MAX_PIXEL:
            raise ErroreLogo("Immagine con troppi pixel: riducila e riprova.")
        img.load()
        if getattr(img, "n_frames", 1) > 1:
            raise ErroreLogo("Le immagini animate non sono ammesse.")
    except ErroreLogo:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as ex:
        raise ErroreLogo("Il file non è un'immagine valida.") from ex
    img = img.convert("RGBA")
    img.thumbnail(DIM_MAX)
    uscita = io.BytesIO()
    img.save(uscita, "PNG", optimize=True)
    return uscita.getvalue()
