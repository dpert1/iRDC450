# NE450-iRDC

Interactive Reference Data Card for NE450

General workflow to create it:
The card artwork and its clickable boxes are generated from the RDC LaTeX source (`NE450 Reference Data Card.tex` in the NE450-Course-Docs repo) by `tools/build_card.py`.
The script compiles the .tex as written, finds every numbered equation on the rendered pages, and draws an invisible box over it with an id starting with `prc-` (`prc-6` for a whole line, or `prc-5-1`, `prc-5-2` for lines where each formula gets its own box; the `SPLIT` table at the top of the script sets which).
It then stacks page 1 and page 2 (without the repeated header) into `NE450_RDC_Both.svg`.
The main page is the index.html (static website). It loads the svg and equations.json and makes every box whose id starts with `prc-` clickable.
Each entry in equations.json is keyed by the box id and holds the popup content (title, equations, variables, description) and an orientation (left or right) based on position in the RDC.
Then when you click on a box, it builds the little callout from that entry.

To update the card after the RDC changes:
1. Run `python3 tools/build_card.py "path/to/NE450 Reference Data Card.tex"` from the repo root (needs pdflatex, poppler, and numpy/pillow/pdfplumber; svgo is optional and minifies the result). It prints the hotspot ids.
2. Make sure equations.json has exactly one entry per printed id, with titles that match the card's numbering.
3. Open index.html through a local web server and click through the changed equations before pushing.

The popup engine is `irdc.js` (with `irdc.css`). Both files are identical in all four card repos (iRDC300, iRDC450, iFNEK, iFNEK_C): make a change in one and copy the file unchanged to the other three. Each index.html only sets the card's SVG and data file names (`window.IRDC = { svg: ..., data: ... }`) and any card-specific popup styles.
Hotspots can be reached with Tab and opened with Enter; Esc or a click outside closes the popup. On phones the card scrolls sideways at full size and the popup appears along the bottom of the screen.
