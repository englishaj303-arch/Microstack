"""Anglické překlady: klíč = český zdrojový text (viz i18n.tr)."""
from __future__ import annotations

EN: dict[str, str] = {
    "zarovnání":
        "alignment",
    "načítání":
        "loading",
    "Neznámý typ pohybu {0!r}; povoleno {1}.":
        "Unknown motion type {0!r}; allowed: {1}.",
    "Prázdný stack – žádné snímky ke zpracování.":
        "Empty stack – there are no frames to process.",
    "gains_out má {0} prvků, potřeba alespoň {1}.":
        "gains_out has {0} elements, at least {1} are needed.",
    "Snímek #{0} má rozměr {1}, očekáváno {2}.":
        "Frame #{0} has size {1}, expected {2}.",
    "Zarovnání snímku {0} selhalo nebo bylo mimo limity; použita identita.":
        "Alignment of frame {0} failed or exceeded the limits; identity used.",
    "{0}×{1}, {2}, překryv {3:.0%}/{4:.0%}":
        "{0}×{1}, {2}, overlap {3:.0%}/{4:.0%}",
    "vlastní pořadí":
        "custom order",
    "Auto-Grid potřebuje alespoň 2 dlaždice.":
        "Auto-Grid needs at least 2 tiles.",
    "Všechny dlaždice musí mít stejný rozměr.":
        "All tiles must have the same size.",
    "hledání sousedů":
        "finding neighbours",
    "Mezi dlaždicemi nebyl nalezen žádný překryv (snímky bez textury nebo příliš malý překryv).":
        "No overlap was found between the tiles (frames without texture or too little overlap).",
    " nemají spolehlivého souseda; mřížku nelze sestavit.":
        " have no reliable neighbour; the grid cannot be built.",
    "Dlaždice ":
        "Tiles ",
    "dávka dokončena":
        "batch finished",
    "Ve vstupní složce nebyly nalezeny žádné snímky.":
        "No images were found in the input folder.",
    "Body musí být různé a vzdálenost kladná.":
        "The points must differ and the distance must be positive.",
    "scale musí být v intervalu (0, 1].":
        "scale must be in the interval (0, 1].",
    "Neplatná šířka nebo měřítko.":
        "Invalid width or scale.",
    "Název profilu musí mít 1–64 znaků.":
        "The profile name must have 1–64 characters.",
    "um_per_px musí být kladné konečné číslo.":
        "um_per_px must be a positive finite number.",
    "Soubor kalibrací je neobvykle velký.":
        "The calibration file is unusually large.",
    "Profil {0!r} neexistuje.":
        "Profile {0!r} does not exist.",
    "Neplatný soubor kalibrací: {0}":
        "Invalid calibration file: {0}",
    "Nalezeno {0} skupin: {1}":
        "Found {0} groups: {1}",
    "Uloženo do":
        "Saved to",
    "musí být alespoň 1":
        "must be at least 1",
    "musí být nezáporné konečné číslo":
        "must be a non-negative finite number",
    "musí být v intervalu (0, 1]":
        "must be in the interval (0, 1]",
    "očekáván tvar ŘÁDKYxSLOUPCE, např. 3x3":
        "expected the form ROWSxCOLUMNS, e.g. 3x3",
    "mode=count: snímků na dlaždici":
        "mode=count: frames per tile",
    "mode=gap: mezera v sekundách":
        "mode=gap: gap in seconds",
    "mřížkové skládání (16 bitů), např. 3x3, nebo auto = rozměry a pořadí se odhadnou ze "
    "snímků; bez volby cv2.Stitcher (8 bitů)":
        "grid stitching (16 bit), e.g. 3x3, or auto = size and order are estimated from "
        "the images; without this option cv2.Stitcher is used (8 bit)",
    "prolnutí švů mozaiky (multiband = Laplaceova pyramida)":
        "mosaic seam blending (multiband = Laplacian pyramid)",
    "překryv řádků v %%":
        "row overlap in %%",
    "překryv sloupců v %%":
        "column overlap in %%",
    "snímek prázdného pozadí":
        "image of the empty background",
    "pozadí pro flatfield=auto: bright = světlé, dark = tmavé (odražené světlo)":
        "background for flatfield=auto: bright = light, dark = dark (reflected light)",
    "bitová hloubka výstupu (8 nebo 16)":
        "output bit depth (8 or 16)",
    "automaticky seřadit snímky":
        "sort frames automatically",
    "SOUBOR.mstack":
        "FILE.mstack",
    "povolit zápis do neprázdné složky":
        "allow writing into a non-empty folder",
    "Vstupní složka neexistuje: {0}":
        "The input folder does not exist: {0}",
    "Výstupní složka {0} není prázdná (použij --overwrite).":
        "The output folder {0} is not empty (use --overwrite).",
    "Auto-Grid: {0}×{1}, {2}, překryv {3:.0%}/{4:.0%}, spolehlivost {5:.0%}":
        "Auto-Grid: {0}×{1}, {2}, overlap {3:.0%}/{4:.0%}, confidence {5:.0%}",
    "CHYBA [{0}]: {1}":
        "ERROR [{0}]: {1}",
    "CHYBA při výpočtu: {0}":
        "ERROR during computation: {0}",
    "VAROVÁNÍ: Auto-Grid si není jistý, zkontrolujte mozaiku.":
        "WARNING: Auto-Grid is not confident, please check the mosaic.",
    "CHYBA při ukládání: {0}":
        "ERROR while saving: {0}",
    "Krok ostření musí být kladné číslo.":
        "The focus step must be a positive number.",
    "Pro výšku jsou potřeba alespoň 2 snímky.":
        "At least 2 frames are needed for height.",
    "Depth mapa musí být 2D pole.":
        "The depth map must be a 2D array.",
    "Souřadnice úsečky musí být konečná čísla.":
        "Line coordinates must be finite numbers.",
    "Úsečka leží mimo obraz.":
        "The line lies outside the image.",
    "Úsečka je příliš krátká.":
        "The line is too short.",
    "Výška světla musí být v rozsahu 0–90°.":
        "The light altitude must be in the range 0–90°.",
    "Azimut a zvýraznění musí být konečná čísla, vyhlazení nezáporné.":
        "Azimuth and exaggeration must be finite numbers, smoothing non-negative.",
    "um_per_px musí být kladné číslo.":
        "um_per_px must be a positive number.",
    "{0}: nepodporovaný datový typ {1}.":
        "{0}: unsupported data type {1}.",
    "{0}: nepodporovaný tvar {1} (vícestránkové a multikanálové TIFFy zatím nejsou "
    "podporovány).":
        "{0}: unsupported shape {1} (multi-page and multi-channel TIFFs are not supported yet).",
    "{0}: obraz je větší než {1} Mpx.":
        "{0}: the image is larger than {1} Mpx.",
    "načtení snímku {0}":
        "loading image {0}",
    "Nelze dekódovat {0} (poškozený nebo nepodporovaný soubor).":
        "Cannot decode {0} (damaged or unsupported file).",
    "{0}: soubor přesahuje limit {1} B.":
        "{0}: the file exceeds the limit of {1} B.",
    "Nepodporovaná přípona {0!r} (povoleno: {1}).":
        "Unsupported extension {0!r} (allowed: {1}).",
    "bits musí být 8 nebo 16.":
        "bits must be 8 or 16.",
    "Snímek {0} má rozměr {1}, očekáváno {2}.":
        "Frame {0} has size {1}, expected {2}.",
    "{0}: poškozený nebo nepodporovaný TIFF ({1}).":
        "{0}: damaged or unsupported TIFF ({1}).",
    "{0}: obraz je větší než povolený limit ({1} Mpx).":
        "{0}: the image is larger than the allowed limit ({1} Mpx).",
    "{0}: TIFF neobsahuje žádný obraz.":
        "{0}: the TIFF contains no image.",
    "{0}: TIFF v barevném prostoru CMYK není podporován (převeďte ho na RGB).":
        "{0}: TIFF in the CMYK colour space is not supported (convert it to RGB).",
    "{0}: nepodporovaný počet kanálů ({1}).":
        "{0}: unsupported number of channels ({1}).",
    "Kódování {0} selhalo.":
        "Encoding {0} failed.",
    "Flat-field vyžaduje RGB pole (h, w, 3), je {0}.":
        "Flat-field requires an RGB array (h, w, 3), got {0}.",
    "Neznámý režim pozadí {0!r}; povoleno 'bright' nebo 'dark'.":
        "Unknown background mode {0!r}; allowed: 'bright' or 'dark'.",
    "Žádné snímky pro odhad pozadí.":
        "No frames for background estimation.",
    "out_dtype musí být 'float32' nebo 'uint16'.":
        "out_dtype must be 'float32' or 'uint16'.",
    "blend musí být jedno z {0}.":
        "blend must be one of {0}.",
    "Pozice dlaždic nejsou konečná čísla.":
        "Tile positions are not finite numbers.",
    "Mozaika by měla {0}×{1} px, což přesahuje limit.":
        "The mosaic would be {0}×{1} px, which exceeds the limit.",
    "skládání mozaiky":
        "composing mosaic",
    "Mřížka {0}×{1} vyžaduje {2} dlaždic, ale je jich {3}.":
        "A {0}×{1} grid requires {2} tiles, but there are {3}.",
    "rows a cols musí být alespoň 1.":
        "rows and cols must be at least 1.",
    "Mřížka je příliš velká (nejvíc {0} řádků/sloupců a {1} dlaždic).":
        "The grid is too large (at most {0} rows/columns and {1} tiles).",
    "Překryv musí být v intervalu <0, 0.9).":
        "The overlap must be in the interval <0, 0.9).",
    "order musí být 'raster' nebo 'snake'.":
        "order must be 'raster' or 'snake'.",
    "Dlaždice #{0} má rozměr {1}, očekáváno {2}.":
        "Tile #{0} has size {1}, expected {2}.",
    "odhad posunů":
        "estimating shifts",
    "Ruční posun pro neexistující dlaždici #{0} (je jich {1}).":
        "Manual offset for a non-existent tile #{0} (there are {1}).",
    "Ruční posun musí být konečné číslo.":
        "A manual offset must be a finite number.",
    "Ruční posun je příliš velký (nejvíc ±{0} px).":
        "The manual offset is too large (at most ±{0} px).",
    "{0} musí být celé číslo.":
        "{0} must be a whole number.",
    "Příliš mnoho dlaždic (nejvíc {0}).":
        "Too many tiles (at most {0}).",
    "Dvě dlaždice nemohou být ve stejné buňce mřížky.":
        "Two tiles cannot be in the same grid cell.",
    "Buňka mimo rozsah mřížky.":
        "Cell outside the grid.",
    "OK: hlavní okno se otevřelo bez chyby.":
        "OK: the main window opened without errors.",
    "CHYBA: {0}\n{1}":
        "ERROR: {0}\n{1}",
    "Chyba je zapsána i do: {0}":
        "The error has also been written to: {0}",
    "{0} CHYBÍ":
        "{0} MISSING",
    "MicroStack – chyba":
        "MicroStack – error",
    "(dialog s chybou se nepodařilo zobrazit: {0})\n":
        "(the error dialog could not be shown: {0})\n",
    "PySide6 není nainstalováno. Spusťte program přes start.bat (Windows) nebo start.sh, "
    "případně: pip install -r requirements.txt":
        "PySide6 is not installed. Start the program with start.bat (Windows) or start.sh, "
        "or run: pip install -r requirements.txt",
    "Předvolby":
        "Preferences",
    "Obecné":
        "General",
    "Automatické úpravy":
        "Autoadjustments",
    "Výkon":
        "Performance",
    "Kalibrace":
        "Calibration",
    "Obnovit výchozí":
        "Restore defaults",
    "Značky: [DATE] [TIME] [PARAMS] [NAME]":
        "Placeholders: [DATE] [TIME] [PARAMS] [NAME]",
    "Rychlost zoomu kolečkem:":
        "Wheel zoom speed:",
    "Velikost lupy:":
        "Magnifier size:",
    "DPI výstupního obrazu (TIFF):":
        "Output image DPI (TIFF):",
    "Šablona názvu souboru:":
        "File name template:",
    "Kvalita JPEG:":
        "JPEG quality:",
    "Největší posun při zarovnání:":
        "Largest shift during alignment:",
    "Největší změna měřítka:":
        "Largest scale change:",
    "Model pohybu:":
        "Motion model:",
    "(systémová dočasná složka)":
        "(system temporary folder)",
    "Složka pro disková cache:":
        "Disk cache folder:",
    "Limit paměti:":
        "Memory limit:",
    "Zpracování po pruzích:":
        "Strip processing:",
    "Řádků v pruhu:":
        "Rows per strip:",
    "Název profilu:":
        "Profile name:",
    "Měřítko:":
        "Scale:",
    "Kalibrační sklíčko – vzdálenost v pixelech:":
        "Calibration slide – distance in pixels:",
    "… odpovídá vzdálenosti:":
        "… corresponds to a distance of:",
    "Spočítat µm/px z kalibračního sklíčka":
        "Compute µm/px from the calibration slide",
    "Přidat / změnit profil":
        "Add / update profile",
    "Odebrat vybraný":
        "Remove selected",
    "Dávkové zpracování":
        "Batch processing",
    "Jak se snímky ve vzorku rozdělí do dlaždic:\npodle podsložek, po pevném počtu snímků, "
    "nebo podle pauzy mezi snímky (čas vzniku souboru).":
        "How the frames of a sample are split into tiles:\nby subfolders, by a fixed number "
        "of frames, or by pauses between frames (file time).",
    " snímků":
        " frames",
    "Přidat složku…":
        "Add folder…",
    "Odebrat vybrané":
        "Remove selected",
    "Výstupní složka…":
        "Output folder…",
    "Výstup: (nezvoleno)":
        "Output: (not selected)",
    "Spustit":
        "Start",
    "Storno":
        "Cancel",
    "Zavřít":
        "Close",
    "Složka se vzorkem":
        "Sample folder",
    "Výstupní složka (podsložka pro každý vzorek)":
        "Output folder (a subfolder per sample)",
    "Dávka dokončena; přehled: batch_report.json":
        "Batch finished; summary: batch_report.json",
    "Automaticky (podle limitu paměti)":
        "Automatic (by memory limit)",
    "Nikdy":
        "Never",
    "Pevný počet řádků":
        "Fixed number of rows",
    "Profily objektivů:":
        "Objective profiles:",
    "Název":
        "Name",
    "Vstup":
        "Input",
    "Výstup":
        "Output",
    "Stav":
        "Status",
    "Podsložky = dlaždice":
        "Subfolders = tiles",
    "Po N snímcích":
        "Every N frames",
    "Podle časové mezery":
        "By time gap",
    "Seskupení:":
        "Grouping:",
    "čeká":
        "waiting",
    "Výstup: {0}":
        "Output: {0}",
    "Dávka":
        "Batch",
    "Přidej složky a zvol výstupní složku.":
        "Add folders and choose an output folder.",
    "Ve výstupní složce už existuje {0} neprázdných složek vzorků (např. {1}). Jejich "
    "obsah se přepíše. Pokračovat?":
        "The output folder already contains {0} non-empty sample folders (e.g. {1}). Their "
        "contents will be overwritten. Continue?",
    "Úloha se ruší; po jejím ukončení okno zavři.":
        "The job is being cancelled; close the window after it finishes.",
    "Přehled se nepodařilo zapsat: {0}":
        "The summary could not be written: {0}",
    "bez snímků":
        "no images",
    "chyba: {0}":
        "error: {0}",
    "Neznámá ikona: {0}":
        "Unknown icon: {0}",
    "{0} · snímek {1}/{2} · {3}":
        "{0} · frame {1}/{2} · {3}",
    "Retuš {0!r}: přehráno {1} tahů":
        "Retouch {0!r}: {1} strokes replayed",
    "Délka: {0:.1f} {1}\nRelief (max – min): {2:.3g} {3}":
        "Length: {0:.1f} {1}\nRelief (max – min): {2:.3g} {3}",
    "Přetáhni sem snímky nebo složku\nnebo použij Soubor → Otevřít snímky":
        "Drop images or a folder here\nor use File → Open images",
    "ZDROJ – původní snímek":
        "SOURCE – original frame",
    "VÝSLEDEK":
        "RESULT",
    "vyber snímek v seznamu vpravo":
        "select a frame in the list on the right",
    "zatím nic nevyrenderováno":
        "nothing rendered yet",
    "Zdrojové snímky:":
        "Source frames:",
    "Obnoví výchozí nastavení skládání (metoda, poloměr, vyhlazení, příprava snímků, mozaika)":
        "Restores the default stacking settings (method, radius, smoothing, frame "
        "preparation, mosaic)",
    "Vyrenderovat":
        "Render",
    "Vyrenderovat výsledek ze zaškrtnutých snímků (Ctrl+R)":
        "Render the result from the checked frames (Ctrl+R)",
    "Zrušit výpočet":
        "Cancel computation",
    "Přiblížení (2 % – 3200 %)":
        "Zoom (2 % – 3200 %)",
    "Soubor":
        "File",
    "Úpravy":
        "Edit",
    "Zobrazení":
        "View",
    "Zdroj i výsledek (2 okna)":
        "Source and result (2 views)",
    "Nápověda":
        "Help",
    "Nástroje":
        "Tools",
    "Vedle sebe":
        "Side by side",
    "Zdroj a výsledek vedle sebe":
        "Source and result side by side",
    "Pod sebou":
        "Stacked",
    "Zdroj a výsledek pod sebou":
        "Source and result one above the other",
    "Jen výsledek":
        "Result only",
    "Jen výsledek (skrýt zdrojový snímek)":
        "Result only (hide the source frame)",
    "Pusť sem snímky nebo složky\n(přidají se do seznamu)":
        "Drop images or folders here\n(they will be added to the list)",
    "Přidáno {0} snímků":
        "Added {0} frames",
    ". Přeskočeno: {0} (nepodporované položky)":
        ". Skipped: {0} (unsupported items)",
    "Přidat snímky":
        "Add images",
    "Obrázky (*.tif *.tiff *.png *.jpg *.jpeg *.bmp)":
        "Images (*.tif *.tiff *.png *.jpg *.jpeg *.bmp)",
    "Ze seznamu odebráno snímků: {0}":
        "Frames removed from the list: {0}",
    "Seznam snímků vyprázdněn.":
        "Frame list cleared.",
    "Ovládání MicroStack":
        "MicroStack controls",
    "<b>Přidání snímků</b><br>Přetáhni soubory nebo složky do okna, nebo Soubor → Otevřít "
    "snímky (Ctrl+O) / Přidat snímky (Ctrl+Shift+O). Složka s podsložkami = každá "
    "podsložka je jedna dlaždice mozaiky.<br><br><b>Okna</b><br>Vlevo je <i>zdrojový "
    "snímek</i> (vybraný v seznamu), vpravo <i>výsledek</i> (vybraný ve filmstripu dole). "
    "Obě okna se posouvají a zvětšují společně.<br><br><b>Zkratky</b><br>Ctrl+R "
    "vyrenderovat · Ctrl+0 přizpůsobit oknu · Ctrl+S uložit · Ctrl+Z / Ctrl+Y zpět / znovu "
    "· Delete odebrat vybraný snímek ze seznamu (ve filmstripu výstup) · Esc ukončit "
    "štětec · F7 dávka · F8 / F9 živé snímání · F1 tato "
    "nápověda.<br><br><b>Myš</b><br>Kolečko = přiblížení, tažení = posun obrazu.":
        "<b>Adding images</b><br>Drag files or folders into the window, or use File → Open "
        "images (Ctrl+O) / Add images (Ctrl+Shift+O). A folder with subfolders = each "
        "subfolder is one mosaic tile.<br><br><b>Views</b><br>The <i>source frame</i> "
        "(selected in the list) is on the left, the <i>result</i> (selected in the "
        "filmstrip below) on the right. Both views pan and zoom "
        "together.<br><br><b>Shortcuts</b><br>Ctrl+R render · Ctrl+0 fit to window · "
        "Ctrl+S save · Ctrl+Z / Ctrl+Y undo / redo · Delete removes the selected frame "
        "from the list (in the filmstrip the output) · Esc leaves the brush · F7 batch · "
        "F8 / F9 live capture · F1 this help.<br><br><b>Mouse</b><br>Wheel = zoom, drag = pan.",
    "O programu MicroStack":
        "About MicroStack",
    "<b>MicroStack {0}</b><br>Skládání ostrých snímků a mozaik z mikroskopu.<br><br>Python "
    "{1} · PySide6 {2}<br>Předvolby a log: {3}":
        "<b>MicroStack {0}</b><br>Focus stacking and mosaics from a "
        "microscope.<br><br>Python {1} · PySide6 {2}<br>Preferences and log: {3}",
    "Otevřít snímky":
        "Open images",
    "Složka s dlaždicemi (podsložky)":
        "Folder with tiles (subfolders)",
    "Odebrat výstup (Delete)":
        "Remove output (Delete)",
    "Výstup „{0}“ odebrán.":
        "Output “{0}” removed.",
    "Uložit":
        "Save",
    "Složka pro uložení":
        "Folder to save into",
    "Uloženo: {0}":
        "Saved: {0}",
    "Uložit projekt":
        "Save project",
    "MicroStack projekt (*.mstack)":
        "MicroStack project (*.mstack)",
    "Projekt uložen: {0}":
        "Project saved: {0}",
    "Načíst projekt":
        "Load project",
    "Projekt načten: {0}. Spusť Render pro výpočet.":
        "Project loaded: {0}. Press Render to compute.",
    ", přeskočeno {0} (chybí zdroj nebo jiná velikost)":
        ", {0} skipped (source missing or different size)",
    "\nKrok Z neznámý – výška je relativní (0–1).":
        "\nZ step unknown – height is relative (0–1).",
    "\nBez kalibrace – vzdálenost v pixelech.":
        "\nNo calibration – distance in pixels.",
    "{0} (posun dlaždic)":
        "{0} (tiles shifted)",
    "Složka, do které kamera ukládá snímky":
        "Folder the camera saves images into",
    "Sleduji {0}: nové snímky půjdou do {1}. F8 = další dlaždice, F9 = náhled hned.":
        "Watching {0}: new frames will go to {1}. F8 = next tile, F9 = preview now.",
    "Sledování složky ukončeno.":
        "Folder watching stopped.",
    "Další snímky půjdou do {0}.":
        "The next frames will go to {0}.",
    "Přidat snímky do seznamu…":
        "Add images to the list…",
    "Odebrat vybrané snímky ze seznamu (Delete)":
        "Remove selected frames from the list (Delete)",
    "Vyprázdnit celý seznam":
        "Clear the whole list",
    "Posunout vybrané snímky dolů":
        "Move selected frames down",
    "Posunout vybrané snímky nahoru":
        "Move selected frames up",
    "Uložit vybraný výstup… (Ctrl+S)":
        "Save selected output… (Ctrl+S)",
    "Nastavení ukládání":
        "Saving settings",
    "Přiblížení 100 % (1 : 1)":
        "Zoom 100 % (1 : 1)",
    "Přizpůsobit oknu (Ctrl+0)":
        "Fit to window (Ctrl+0)",
    "Oddálit":
        "Zoom out",
    "Přiblížit":
        "Zoom in",
    "Otevřít snímky…":
        "Open images…",
    "Otevřít složku (dlaždice)…":
        "Open folder (tiles)…",
    "Dávkové zpracování…":
        "Batch processing…",
    "Sledovat složku (živé snímání)…":
        "Watch folder (live capture)…",
    "Živé snímání: další dlaždice":
        "Live capture: next tile",
    "Živé snímání: náhled hned":
        "Live capture: preview now",
    "Živé snímání: ukončit sledování":
        "Live capture: stop watching",
    "Uložit…":
        "Save…",
    "Uložit vše…":
        "Save all…",
    "Uložit projekt…":
        "Save project…",
    "Načíst projekt…":
        "Load project…",
    "Konec":
        "Exit",
    "Zpět (retuš)":
        "Undo (retouch)",
    "Znovu (retuš)":
        "Redo (retouch)",
    "Předvolby…":
        "Preferences…",
    "Přizpůsobit oknu":
        "Fit to window",
    "Okna stejně velká":
        "Equal view sizes",
    "Ovládání a zkratky":
        "Controls and shortcuts",
    "O programu":
        "About",
    "Otevřít snímky (Ctrl+O)":
        "Open images (Ctrl+O)",
    "Ovládání a zkratky (F1)":
        "Controls and shortcuts (F1)",
    "Počkej na dokončení výpočtu a zkus to znovu.":
        "Wait for the computation to finish and try again.",
    "V přetažených položkách nejsou žádné podporované snímky (.tif .png .jpg .bmp).":
        "The dropped items contain no supported images (.tif .png .jpg .bmp).",
    "Všechny přetažené snímky už v seznamu jsou.":
        "All dropped images are already in the list.",
    ", nových dlaždic: {0}":
        ", new tiles: {0}",
    "Složka neobsahuje žádné snímky.":
        "The folder contains no images.",
    "Výpočet už běží – počkej na dokončení, nebo ho zruš.":
        "A computation is already running – wait for it to finish or cancel it.",
    "Nejdřív otevři snímky (Ctrl+O).":
        "Open images first (Ctrl+O).",
    "Žádný snímek není zaškrtnutý.":
        "No frame is checked.",
    "Renderuji…":
        "Rendering…",
    "Probíhá skládání ({0})…\n0 %":
        "Stacking ({0})…\n0 %",
    "probíhá skládání…":
        "stacking…",
    "MicroStack {0} – renderuji…":
        "MicroStack {0} – rendering…",
    "Renderuji… {0} %":
        "Rendering… {0} %",
    "Probíhá skládání ({0})…\n{1}\n{2} %":
        "Stacking ({0})…\n{1}\n{2} %",
    "MicroStack {0} – renderuji {1} %":
        "MicroStack {0} – rendering {1} %",
    "Úloha byla zrušena.":
        "The job was cancelled.",
    "Výstup {0!r} je prázdný a byl vynechán.":
        "Output {0!r} is empty and was left out.",
    "Výstup „{0}“ není uložený. Odebrat ho?":
        "Output “{0}” is not saved. Remove it?",
    "Vyber výstup ve filmstripu.":
        "Select an output in the filmstrip.",
    "Retuš zdrojovými snímky není pro tento výstup dostupná (mozaika z cv2.Stitcher nebo z "
    "ní odvozený výstup). Jako zdroj lze použít jiný výstup.":
        "Retouching from source frames is not available for this output (a cv2.Stitcher "
        "mosaic or an output derived from one). Another output can be used as the source.",
    "Pro tento výstup použij jiný výstup jako zdroj.":
        "Use another output as the source for this one.",
    "Dlaždice pod kurzorem: {0}":
        "Tile under the cursor: {0}",
    "V této složce už existuje {0} souborů se stejným názvem (např. {1}). Přepsat je?":
        "This folder already contains {0} files with the same name (e.g. {1}). Overwrite them?",
    "Není co ukládat – otevři snímky.":
        "Nothing to save – open some images.",
    "Chybí {0} souborů (např. {1}).":
        "{0} files are missing (e.g. {1}).",
    "Projekt obsahuje {0} tahů retuše. Přehrají se, jakmile vyrenderuješ výstup se stejným "
    "názvem ({1}).":
        "The project contains {0} retouch strokes. They will be replayed once you render "
        "an output with the same name ({1}).",
    "Obnoveno {0} ručních posunů dlaždic.":
        "Restored {0} manual tile offsets.",
    "Vyber výstup, který je mozaika sešitá mřížkou (Rendering: Skládání dlaždic).":
        "Select an output that is a grid-stitched mosaic (Rendering: Tile stitching).",
    "Mozaika z {0} dlaždic. Zapni režim, klikni na dlaždici a posuň ji šipkami. „Použít“ "
    "uloží výsledek jako nový výstup (retuš původního výstupu se do něj nepřenáší).":
        "Mosaic of {0} tiles. Turn the mode on, click a tile and move it with the arrows. "
        "“Use” stores the result as a new output (retouching of the original output is not "
        "carried over).",
    "Tento výstup nemá hloubkovou mapu (použij metodu B a výstup jedné dlaždice).":
        "This output has no depth map (use method B and a single-tile output).",
    "Klikni na druhý bod profilu.":
        "Click the second point of the profile.",
    "Nejdřív klikni na dlaždici v mozaice.":
        "Click a tile in the mosaic first.",
    "Přeskládání selhalo: {0}":
        "Recomposing failed: {0}",
    "Žádná změna k uložení.":
        "No change to apply.",
    "Sledování složky není zapnuté.":
        "Folder watching is not active.",
    "Live: +{0} snímků do {1}":
        "Live: +{0} frames to {1}",
    "Aktuální dlaždice je prázdná – nejdřív přidej snímky.":
        "The current tile is empty – add frames first.",
    "Neuložených výstupů: {0}. Při zavření o ně přijdeš. Zavřít přesto?":
        "Unsaved outputs: {0}. They will be lost when you close. Close anyway?",
    "Ruším výpočet, okno se potom zavře…":
        "Cancelling the computation, the window will then close…",
    "Poškozené předvolby: {0}":
        "Damaged preferences: {0}",
    "Poškozené kalibrace: {0}":
        "Damaged calibrations: {0}",
    "Složku nelze načíst: {0}":
        "The folder cannot be read: {0}",
    "Zdrojové snímky ({0}):":
        "Source frames ({0}):",
    "Zdrojové snímky ({0}/{1}):":
        "Source frames ({0}/{1}):",
    "Náhled nelze načíst: {0}":
        "Cannot load the preview: {0}",
    "Auto-Grid si není jistý, jak dlaždice na sebe navazují (spolehlivost {0:.0%}). "
    "Zkontroluj mozaiku, případně zadej rozměry mřížky ručně.":
        "Auto-Grid is not sure how the tiles connect (confidence {0:.0%}). Check the "
        "mosaic, or enter the grid size manually.",
    "Některé kroky selhaly:\n{0}":
        "Some steps failed:\n{0}",
    "Zdrojové snímky se nabízejí podle dlaždice pod kurzorem.":
        "Source frames are offered according to the tile under the cursor.",
    "Zdrojový výstup musí být jiný než retušovaný.":
        "The source output must differ from the one being retouched.",
    "Uložení selhalo: {0}":
        "Saving failed: {0}",
    "Projekt se nepodařilo uložit: {0}":
        "The project could not be saved: {0}",
    "Projekt nelze načíst: {0}":
        "The project cannot be loaded: {0}",
    "Projekt obsahuje {0} masek retuší bez záznamu tahů; starší soubor nelze přehrát.":
        "The project contains {0} retouch masks without a stroke record; an older file "
        "cannot be replayed.",
    "Retuš výstupu {0!r} nelze obnovit: {1}":
        "Retouch of output {0!r} cannot be restored: {1}",
    "Výpočet ještě běží.":
        "A computation is still running.",
    "Předvolby se nepodařilo uložit: {0}":
        "Preferences could not be saved: {0}",
    "Předvolby: {0} Použity výchozí":
        "Preferences: {0} Defaults used",
    "Kalibrace: {0}":
        "Calibration: {0}",
    "; poškozený soubor je zazálohován jako {0}.":
        "; the damaged file was backed up as {0}.",
    " Poškozený soubor je zazálohován jako {0}.":
        " The damaged file was backed up as {0}.",
    "Skládání":
        "Stacking",
    "Retuš":
        "Retouch",
    "Tón":
        "Tone",
    "Dlaždice":
        "Tiles",
    "Hloubka":
        "Depth",
    "Text a měřítko":
        "Text and scale",
    "Ukládání":
        "Saving",
    "Výsledek se zobrazí po stisknutí „Vyrenderovat“":
        "The result appears after you press “Render”",
    "Metody A a B: poloměr okolí (px), v němž se hodnotí ostrost.\nVětší = klidnější "
    "výsledek, ale rozmazanější hrany.\nMetoda C ho nepoužívá.":
        "Methods A and B: neighbourhood radius (px) in which sharpness is "
        "evaluated.\nLarger = calmer result but blurrier edges.\nMethod C does not use it.",
    "Poloměr:":
        "Radius:",
    "Metody A a B: vyhlazení váhových map mezi snímky.\nVětší = plynulejší přechody, menší "
    "= přesnější ostré hrany.":
        "Methods A and B: smoothing of the weight maps between frames.\nLarger = smoother "
        "transitions, smaller = more precise sharp edges.",
    "Vyhlazení:":
        "Smoothing:",
    "Zarovnat snímky":
        "Align frames",
    "Vyrovná posun a změnu měřítka mezi snímky stacku (focus breathing).":
        "Compensates shift and scale changes between the frames of a stack (focus breathing).",
    "Automaticky seřadit snímky":
        "Sort frames automatically",
    "Seřadí snímky podle polohy zaostření; použij, když názvy souborů neodpovídají pořadí "
    "snímání.":
        "Sorts frames by focus position; use it when file names do not match the capture order.",
    "off = bez korekce; auto = pozadí se odhadne ze snímků; reference = použije se snímek "
    "prázdného pozadí.":
        "off = no correction; auto = the background is estimated from the frames; "
        "reference = an image of the empty background is used.",
    "Pohyb:":
        "Motion:",
    "Korekce osvětlení:":
        "Illumination correction:",
    "Příprava snímků":
        "Frame preparation",
    "Skládat dlaždice do mozaiky (mřížka, 16 bitů)":
        "Stitch tiles into a mosaic (grid, 16 bit)",
    "Zjistit mřížku automaticky":
        "Detect the grid automatically",
    "Rozměry mřížky, pořadí snímání a překryv se odhadnou z obsahu dlaždic.\nNa hladkém "
    "pozadí bez textury to nemusí vyjít.":
        "Grid size, capture order and overlap are estimated from the tile contents.\nOn a "
        "smooth background without texture this may fail.",
    "Laplaceova pyramida: jas pozadí se prolne plynule na široké ploše, ostré hrany "
    "zůstanou ostré. Je pomalejší.":
        "Laplacian pyramid: background brightness blends smoothly over a wide area, sharp "
        "edges stay sharp. It is slower.",
    "Řádky:":
        "Rows:",
    "Sloupce:":
        "Columns:",
    "Překryv řádků:":
        "Row overlap:",
    "Překryv sloupců:":
        "Column overlap:",
    "Pořadí snímání:":
        "Capture order:",
    "Prolnutí švů:":
        "Seam blending:",
    "Skládání dlaždic (mozaika)":
        "Tile stitching (mosaic)",
    "Příprava snímků: {0}":
        "Frame preparation: {0}",
    "Skládání dlaždic: {0}":
        "Tile stitching: {0}",
    "Snímek prázdného pozadí":
        "Image of the empty background",
    "Obrázky (*.tif *.tiff *.png *.jpg *.jpeg)":
        "Images (*.tif *.tiff *.png *.jpg *.jpeg)",
    "Štětec (malovat do výsledku)":
        "Brush (paint into the result)",
    "Použít jiný výstup jako zdroj":
        "Use another output as the source",
    "Velikost štětce:":
        "Brush size:",
    "100 % = ostrý okraj štětce, 0 % = plynulý přechod.":
        "100 % = hard brush edge, 0 % = smooth transition.",
    "Tvrdost štětce:":
        "Brush hardness:",
    "100 % = štětec přepíše vše; menší hodnota přepíše jen místa, kde se zdroj málo liší "
    "od výsledku.":
        "100 % = the brush overwrites everything; a lower value only overwrites places "
        "where the source differs little from the result.",
    "Tolerance barvy:":
        "Colour tolerance:",
    "Jas:":
        "Brightness:",
    "Zobrazit hloubkovou mapu":
        "Show depth map",
    "Zobrazit mapu zdrojů":
        "Show source map",
    "(ruční hodnota)":
        "(manual value)",
    "Objektiv:":
        "Objective:",
    "Vložit měřítko do vybraného výstupu":
        "Insert scale bar into the selected output",
    "Formát:":
        "Format:",
    "Bitová hloubka:":
        "Bit depth:",
    "Uložit vybraný výstup":
        "Save selected output",
    "Uložit všechny výstupy":
        "Save all outputs",
    "Metoda skládání:":
        "Stacking method:",
    "Metoda A (vážený průměr)":
        "Method A (weighted average)",
    "Metoda B (hloubková mapa)":
        "Method B (depth map)",
    "Metoda C (pyramida)":
        "Method C (pyramid)",
    "Hadovitě (snake)":
        "Snake",
    "Po řádcích (raster)":
        "By rows (raster)",
    "Vážený průměr (softmax)":
        "Weighted average (softmax)",
    "Laplaceova pyramida (multiband)":
        "Laplacian pyramid (multiband)",
    "bez zarovnání":
        "no alignment",
    "korekce osvětlení":
        "illumination correction",
    "řazení":
        "sorting",
    "Zdrojový snímek:":
        "Source frame:",
    "Zpět":
        "Undo",
    "Znovu":
        "Redo",
    " (automaticky)":
        " (automatic)",
    "Černý bod:":
        "Black point:",
    "Bílý bod:":
        "White point:",
    "Kontrast:":
        "Contrast:",
    "Úpravy mění jen zobrazení; ukládaná data zůstávají beze změny.":
        "Adjustments change only the display; saved data stay unchanged.",
    "Posun dlaždic (klikni na dlaždici v mozaice)":
        "Shift tiles (click a tile in the mosaic)",
    "Dlaždice: –":
        "Tile: –",
    "Krok:":
        "Step:",
    "Posun: 0, 0 px":
        "Offset: 0, 0 px",
    "Reset dlaždice":
        "Reset tile",
    "Reset všech":
        "Reset all",
    "Použít jako nový výstup":
        "Use as a new output",
    "Vyber výstup, který je mozaika sešitá mřížkou. Šipky na klávesnici posouvají vybranou "
    "dlaždici o jeden krok.":
        "Select an output that is a grid-stitched mosaic. The keyboard arrows move the "
        "selected tile by one step.",
    "Posun: {0:g}, {1:g} px":
        "Offset: {0:g}, {1:g} px",
    "neznámý":
        "unknown",
    "Krok ostření (Z):":
        "Focus step (Z):",
    "Profil: klikni na dva body v obraze":
        "Profile: click two points in the image",
    "Zobrazit stínovaný reliéf (hillshade)":
        "Show shaded relief (hillshade)",
    "Azimut světla:":
        "Light azimuth:",
    "Výška světla:":
        "Light altitude:",
    "Zvýraznění výšky:":
        "Height exaggeration:",
    "Dostupné jen pro výstupy s hloubkovou mapou (metoda B).":
        "Available only for outputs with a depth map (method B).",
    "Histogram (logaritmický):":
        "Histogram (logarithmic):",
    "Dlaždice: {0}":
        "Tile: {0}",
    "Musí platit 0 <= černý bod < bílý bod <= 1.":
        "0 <= black point < white point <= 1 must hold.",
    "Gamma musí být v rozsahu 0,1–10.":
        "Gamma must be in the range 0.1–10.",
    "Kontrast musí být v rozsahu -1..1.":
        "Contrast must be in the range -1..1.",
    "scale musí být kladné.":
        "scale must be positive.",
    "Prázdná oblast.":
        "Empty region.",
    "Na {0} je potřeba přibližně {1:.1f} GB paměti, volných je jen {2:.1f} GB. Zavři jiné "
    "programy, nebo použij menší snímky (případně zmenšení při načtení).":
        "About {1:.1f} GB of memory is needed for {0}, but only {2:.1f} GB is free. Close "
        "other programs, or use smaller images (or downscale on load).",
    "Složka neexistuje: {0}":
        "The folder does not exist: {0}",
    "idle_seconds i min_new_frames musí být kladné.":
        "idle_seconds and min_new_frames must be positive.",
    "Neznámý režim seskupení {0!r}.":
        "Unknown grouping mode {0!r}.",
    "per_group musí být alespoň 1.":
        "per_group must be at least 1.",
    "Skupina {0} neobsahuje žádné snímky.":
        "Group {0} contains no frames.",
    "Nepodporovaná přípona {0!r}.":
        "Unsupported extension {0!r}.",
    "Neznámá metoda {0!r}.":
        "Unknown method {0!r}.",
    "Neznámý typ pohybu {0!r}.":
        "Unknown motion type {0!r}.",
    "out_bits musí být 8 nebo 16.":
        "out_bits must be 8 or 16.",
    "radius a smoothing musí být v rozsahu 0–1000.":
        "radius and smoothing must be in the range 0–1000.",
    "flatfield musí být jedno z {0}.":
        "flatfield must be one of {0}.",
    "flatfield_bg musí být jedno z {0}.":
        "flatfield_bg must be one of {0}.",
    "Režim flatfield=reference vyžaduje flatfield_path.":
        "The flatfield=reference mode requires flatfield_path.",
    "memory_limit_mb musí být kladné.":
        "memory_limit_mb must be positive.",
    "strip_rows musí být None, 0 nebo alespoň {0}.":
        "strip_rows must be None, 0 or at least {0}.",
    "Maska není platný PNG.":
        "The mask is not a valid PNG.",
    "Síťové ani zařízení cesty nejsou v projektu povoleny: {0!r}.":
        "Network and device paths are not allowed in a project: {0!r}.",
    "Nepodporovaný typ souboru v projektu: {0!r}.":
        "Unsupported file type in the project: {0!r}.",
    "Neplatné pozice dlaždic v projektu.":
        "Invalid tile positions in the project.",
    "Nastavení v projektu je neplatné: {0}":
        "The settings in the project are invalid: {0}",
    "Neplatná matice zarovnání.":
        "Invalid alignment matrix.",
    "Nepodporovaná verze projektu: {0!r}.":
        "Unsupported project version: {0!r}.",
    "Neplatné um_per_px.":
        "Invalid um_per_px.",
    "Pole config a grid musí být objekty.":
        "The config and grid fields must be objects.",
    "calibration_profile musí být text.":
        "calibration_profile must be text.",
    "Poškozený project.json: {0}":
        "Damaged project.json: {0}",
    "Nelze otevřít projekt: {0}":
        "Cannot open the project: {0}",
    "Archiv obsahuje příliš mnoho položek.":
        "The archive contains too many entries.",
    "Archiv neobsahuje project.json.":
        "The archive does not contain project.json.",
    "project.json je příliš velký.":
        "project.json is too large.",
    "Neplatný název masky {0!r}.":
        "Invalid mask name {0!r}.",
    "Maska {0!r} se nepodařilo zakódovat.":
        "Mask {0!r} could not be encoded.",
    "Každý posun dlaždice musí mít přesně 2 souřadnice.":
        "Each tile offset must have exactly 2 coordinates.",
    "Nepovolená položka v archivu: {0!r}.":
        "Entry not allowed in the archive: {0!r}.",
    "Neplatný JSON: {0}":
        "Invalid JSON: {0}",
    "Maska {0} je příliš velká.":
        "Mask {0} is too large.",
    "Maska {0} má příliš mnoho pixelů.":
        "Mask {0} has too many pixels.",
    "Maska {0} nejde dekódovat.":
        "Mask {0} cannot be decoded.",
    "Neplatné ruční posuny dlaždic: {0}":
        "Invalid manual tile offsets: {0}",
    "Neplatný záznam retuše.":
        "Invalid retouch record.",
    "Velikost štětce musí být 1–20 000 px.":
        "The brush size must be 1–20,000 px.",
    "Neplatné parametry štětce.":
        "Invalid brush parameters.",
    "cache_size musí být alespoň 1.":
        "cache_size must be at least 1.",
    "Plátno musí být pole (h, w, 3) typu float32 nebo uint16.":
        "The canvas must be an (h, w, 3) array of type float32 or uint16.",
    "Souřadnice tahu musí být konečná čísla.":
        "Stroke coordinates must be finite numbers.",
    "Zdrojový výstup má jiný rozměr než plátno.":
        "The source output has a different size than the canvas.",
    "Retuš zdrojovými snímky není pro tento výstup dostupná.":
        "Retouching from source frames is not available for this output.",
    "body tahu":
        "stroke points",
    "příliš mnoho bodů retuše v projektu":
        "too many retouch points in the project",
    "zdroj tahu":
        "stroke source",
    "Neplatný tah retuše: {0}":
        "Invalid retouch stroke: {0}",
    "mouse_speed musí být 10–500.":
        "mouse_speed must be 10–500.",
    "Neznámá velikost lupy.":
        "Unknown magnifier size.",
    "dpi musí být 30–2400.":
        "dpi must be 30–2400.",
    "jpeg_quality musí být 1–100.":
        "jpeg_quality must be 1–100.",
    "max_shift_pct musí být v intervalu (0, 50>.":
        "max_shift_pct must be in the interval (0, 50>.",
    "max_scale_pct musí být v intervalu (0, 50>.":
        "max_scale_pct must be in the interval (0, 50>.",
    "memory_limit_mb musí být alespoň 100.":
        "memory_limit_mb must be at least 100.",
    "Šablona názvu musí mít 1–200 znaků.":
        "The name template must have 1–200 characters.",
    "Neznámý typ pohybu.":
        "Unknown motion type.",
    "cache_dir musí být text nebo prázdné.":
        "cache_dir must be text or empty.",
    "last_profile musí být text nebo prázdné.":
        "last_profile must be text or empty.",
    "{0} musí být číslo.":
        "{0} must be a number.",
    "Soubor předvoleb je neobvykle velký.":
        "The preferences file is unusually large.",
    "Neplatný soubor předvoleb: {0}":
        "Invalid preferences file: {0}",
    "skládání":
        "stacking",
    "Maximální podporovaný počet snímků ve stacku je 65535.":
        "The maximum supported number of frames in a stack is 65535.",
    "Snímky jsou příliš malé (min. 32 px na kratší straně).":
        "The images are too small (at least 32 px on the shorter side).",
    "Neznámá metoda {0!r}; povoleno A, B, C.":
        "Unknown method {0!r}; allowed: A, B, C.",
    "Počet masek neodpovídá počtu snímků.":
        "The number of masks does not match the number of frames.",
    "levels musí být 1 až {0} (obraz {1}×{2}).":
        "levels must be 1 to {0} (image {1}×{2}).",
    "Žádné dlaždice k sešití.":
        "No tiles to stitch.",
    "mode musí být 'scans' nebo 'panorama'.":
        "mode must be 'scans' or 'panorama'.",
    "Dlaždice #{0} musí být RGB pole (h, w, 3), je {1}.":
        "Tile #{0} must be an RGB array (h, w, 3), got {1}.",
    "OpenCV Stitcher selhal: {0}":
        "OpenCV Stitcher failed: {0}",
    "Stitcher status {0}":
        "Stitcher status {0}",
    "Málo snímků nebo nenalezen dostatek shodných bodů mezi dlaždicemi.":
        "Too few images, or not enough matching points were found between the tiles.",
    "Selhal odhad transformace (dlaždice se nepřekrývají nebo mají málo textury).":
        "Transform estimation failed (the tiles do not overlap or have little texture).",
    "Selhalo doladění parametrů.":
        "Parameter refinement failed.",
    "Soubor cache je zkrácený.":
        "The cache file is truncated.",
    "Neočekávaný formát souboru cache.":
        "Unexpected cache file format.",
    "Složka pro disková cache":
        "Disk cache folder",
    "Jazyk / Language:":
        "Jazyk / Language:",
    "Jazyk se změní po restartu programu.":
        "The language will change after you restart the program.",
    "projekt.mstack":
        "project.mstack",
    "%d.%m.%Y %H:%M":
        "%Y-%m-%d %H:%M",
    "jazyk rozhraní a hlášení (výchozí: z předvoleb programu)":
        "language of the interface and messages (default: from the program preferences)",
    "Neznámý jazyk.":
        "Unknown language.",
    "Podrobnosti jsou v souboru:\n{0}":
        "Details are in the file:\n{0}",
    "Použití: microstack-gui [--version] [--check] [--help]\n"
    "  --version  vypíše verzi\n"
    "  --check    zkontroluje prostředí (otevře okno bez zobrazení)\n"
    "  --help     vypíše tuto nápovědu":
        "Usage: microstack-gui [--version] [--check] [--help]\n"
        "  --version  print the version\n"
        "  --check    check the environment (opens the window without showing it)\n"
        "  --help     print this help",
    "hotovo":
        "done",
    "ostrost":
        "sharpness",
    "pyramida":
        "pyramid",
    "zapnuto":
        "on",
    "vypnuto":
        "off",
    "mozaiku":
        "the mosaic",
}
