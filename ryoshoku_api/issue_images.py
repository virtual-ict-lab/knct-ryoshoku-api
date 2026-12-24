# SPDX-FileCopyrightText: 2026 mothue
# SPDX-License-Identifier: AGPL-3.0-only

"""Capture the PDF cells whose OCR needs review, with the uncertain lines outlined."""
import copy
import json
import logging
from pathlib import PurePosixPath
import pdfplumber
from PIL import ImageDraw
from ryoshoku_ocr.layout import OCR_DPI, render_cell
from ryoshoku_ocr.menu import MEALS, require, validate_raw

log = logging.getLogger('api.issue_images')
OUTLINE_COLORS = {'low_confidence': (220, 38, 38), 'needs_review': (234, 138, 0)}
OUTLINE_PADDING = 3
OUTLINE_WIDTH = 3


def render_issues(page, cell, meal):
    require([(line['text'], line['confidence']) for line in cell['lines']]
            == [(line['rawText'], line['confidence']) for line in meal['lines']], 'Saved OCR lines do not match menu')
    # Line boxes are pixels of the image given to OCR, so render it identically.
    image = render_cell(page, cell['bbox'], OCR_DPI)
    draw = ImageDraw.Draw(image)
    for issue in meal['issues']:
        if issue['lineIndex'] is None:
            continue
        box = cell['lines'][issue['lineIndex']]['box']
        if not box:
            continue
        xs, ys = zip(*box)
        draw.rectangle((max(min(xs) - OUTLINE_PADDING, 0), max(min(ys) - OUTLINE_PADDING, 0),
                        min(max(xs) + OUTLINE_PADDING, image.width - 1), min(max(ys) + OUTLINE_PADDING, image.height - 1)),
                       outline=OUTLINE_COLORS[issue['code']], width=OUTLINE_WIDTH)
    return image


def add_issue_images(menu, snapshot, pdf_path, root):
    """Save captures below root and return a menu copy that references them.

    Captures only supplement the menu: a failure omits the image, never the menu.
    """
    targets = [(column, day['date'], name) for column, day in enumerate(menu['days'])
               for name in MEALS if day[name]['issues']]
    if not targets:
        return menu
    menu = copy.deepcopy(menu)
    try:
        raw = validate_raw(json.loads((snapshot / 'raw.json').read_text(encoding='utf-8')))
        cells = {(cell['column'], cell['meal']): cell for cell in raw['cells']}
        with pdfplumber.open(snapshot / 'source.pdf') as pdf:
            for column, date, name in targets:
                meal = menu['days'][column][name]
                path = PurePosixPath(pdf_path).with_suffix('') / f'{date}-{name}.png'
                try:
                    image = render_issues(pdf.pages[0], cells[column, name], meal)
                    target = root / str(path)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    image.save(target, format='PNG', dpi=(OCR_DPI, OCR_DPI), optimize=True)
                except Exception:
                    log.warning('Could not capture uncertain cell %s', path, exc_info=True)
                    continue
                meal['issueImage'] = str(path)
    except Exception:
        log.warning('Could not capture uncertain cells of %s', pdf_path, exc_info=True)
    return menu
