# SPDX-FileCopyrightText: 2026 mothue
# SPDX-License-Identifier: AGPL-3.0-only

from io import BytesIO
import json
from urllib.request import urlopen

from PIL import Image

from ryoshoku_api.archive import Archive
from ryoshoku_api.publish import publish
from ryoshoku_api.server import create_server
from support import pdf_bytes, running
from test_archive import cfg, ingest, raw_for

BOX = [[20, 20], [60, 20], [60, 40], [20, 40]]


def raw_with(lines, bbox=(0, 0, 72, 36)):
    raw = raw_for('2026/10/12', '2026/10/18')
    for cell in raw['cells']:
        cell['bbox'] = [0, 0, 72, 36]
        cell['lines'] = [dict(text='ごはん', confidence=.99, box=BOX)]
    target = next(c for c in raw['cells'] if (c['column'], c['meal']) == (1, 'lunch'))
    target.update(bbox=list(bbox), lines=lines)
    return raw


def published(tmp_path, raw):
    config = cfg(tmp_path)
    archive = Archive(config)
    entry = ingest(archive, pdf_bytes(rgb=(1, 1, 1)), raw=raw)
    publish(config, today='2026-10-17')
    api = json.loads((config.public_dir / 'kondate.json').read_text())
    return config, archive, entry, api['weeks'][0]


def test_uncertain_lines_are_outlined_and_only_their_meal_gets_an_image(tmp_path):
    lines = [dict(text='ごはん', confidence=.99, box=[[100, 20], [140, 20], [140, 40], [100, 40]]),
             dict(text='8', confidence=.2, box=BOX),
             dict(text='汁', confidence=.7, box=[[20, 70], [60, 70], [60, 90], [20, 90]])]
    config, archive, entry, week = published(tmp_path, raw_with(lines))
    path = entry['path'].removesuffix('.pdf') + '/2026-10-13-lunch.png'
    images = {(day['date'], meal): day[meal]['issueImage'] for day in week['days']
              for meal in ('breakfast', 'lunch', 'dinner') if 'issueImage' in day[meal]}
    assert images == {('2026-10-13', 'lunch'): path}
    assert json.loads((config.public_dir / entry['path']).with_suffix('.json').read_text()) == week
    # Captures are publication output; saved OCR stays untouched.
    assert 'issueImage' not in (archive.snapshot(entry['sha256']) / 'menu.json').read_text()
    with running(create_server(config, port=0)) as base, urlopen(f'{base}/{path}') as response:
        assert response.headers.get_content_type() == 'image/png'
        with Image.open(BytesIO(response.read())) as image:
            assert image.size == (240, 120)
            assert image.getpixel((17, 30)) == (220, 38, 38)
            assert image.getpixel((17, 80)) == (234, 138, 0)
            assert image.getpixel((97, 30)) == (255, 255, 255)
            assert image.getpixel((40, 30)) == (255, 255, 255)


def test_empty_result_publishes_the_cell_without_outlines(tmp_path):
    config, _, _, week = published(tmp_path, raw_with([]))
    with Image.open(config.public_dir / week['days'][1]['lunch']['issueImage']) as image:
        assert image.getcolors() == [(240 * 120, (255, 255, 255))]


def test_capture_failure_still_publishes_the_menu(tmp_path):
    lines = [dict(text='汁', confidence=.7, box=BOX)]
    _, _, _, week = published(tmp_path, raw_with(lines, bbox=(0, 0, 500, 500)))
    meal = week['days'][1]['lunch']
    assert meal['text'] == '汁' and 'issueImage' not in meal
