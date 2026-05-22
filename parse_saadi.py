#!/usr/bin/env python3
"""Parse Tafsir as-Saadi from EPUB files into per-surah JSON files."""

import zipfile
import json
import re
import os
from pathlib import Path
from bs4 import BeautifulSoup

EPUB_FILES = [
    ('saadi_source/tafsir-saadi-1.epub', 1),   # surahs 1–9
    ('saadi_source/tafsir-saadi-2.epub', 10),  # surahs 10–30
    ('saadi_source/tafsir-saadi-3.epub', 31),  # surahs 31–114
]

SKIP_STEMS = {'000', 'cover', 'TOC'}


def should_skip(file_path: str) -> bool:
    stem = Path(file_path).stem
    return stem.startswith('_') or stem in SKIP_STEMS


def clean_text(elem) -> str:
    text = elem.get_text(separator=' ')
    text = text.replace('\xa0', ' ')
    text = re.sub(r' +', ' ', text)
    return text.strip()


def get_spine_paths(zf: zipfile.ZipFile) -> list[str]:
    with zf.open('META-INF/container.xml') as f:
        container = BeautifulSoup(f.read(), 'xml')

    opf_path = container.find('rootfile')['full-path']
    opf_dir = str(Path(opf_path).parent)

    with zf.open(opf_path) as f:
        opf = BeautifulSoup(f.read(), 'xml')

    id_to_href = {item.get('id'): item.get('href') for item in opf.find_all('item')}

    paths = []
    for itemref in opf.find_all('itemref'):
        href = id_to_href.get(itemref.get('idref'), '')
        if href.endswith(('.xhtml', '.html')):
            paths.append(str(Path(opf_dir) / href))
    return paths


def build_text(verse: str, commentary: list[str]) -> str:
    if commentary:
        return f'{verse} [[{chr(10).join(commentary)}]]'
    return verse


def parse_epub(epub_path: str, starting_surah: int) -> dict[int, list]:
    """Return {surah_num: [{"sura": N, "ayat": M, "text": "..."}]}."""
    surahs: dict[int, list] = {}
    current_surah = starting_surah - 1
    current_ayat: int | None = None
    current_verse: str = ''
    commentary: list[str] = []

    with zipfile.ZipFile(epub_path) as zf:
        for file_path in get_spine_paths(zf):
            if should_skip(file_path):
                continue
            try:
                with zf.open(file_path) as f:
                    soup = BeautifulSoup(f.read(), 'html.parser')
            except KeyError:
                continue

            body = soup.find('body')
            if not body:
                continue

            for elem in body.children:
                if not getattr(elem, 'name', None):
                    continue

                if elem.name == 'h2' and 'Толкование суры' in clean_text(elem):
                    # Flush pending ayat before moving to next surah
                    if current_ayat is not None and current_surah > 0:
                        surahs.setdefault(current_surah, []).append({
                            'sura': current_surah,
                            'ayat': current_ayat,
                            'text': build_text(current_verse, commentary),
                        })
                        current_ayat = None
                        current_verse = ''
                        commentary = []
                    current_surah += 1
                    surahs.setdefault(current_surah, [])

                elif elem.name == 'p':
                    classes = elem.get('class', [])

                    if 'quran' in classes:
                        # Flush previous ayat
                        if current_ayat is not None:
                            surahs.setdefault(current_surah, []).append({
                                'sura': current_surah,
                                'ayat': current_ayat,
                                'text': build_text(current_verse, commentary),
                            })
                            current_verse = ''
                            commentary = []
                        text = clean_text(elem)
                        m = re.match(r'\((\d+)\)\s*(.*)', text, re.DOTALL)
                        if m:
                            current_ayat = int(m.group(1))
                            current_verse = m.group(2).strip()
                        # basmala-style quran without number: skip

                    elif 'basmala' in classes:
                        pass  # Surah opening formula, not an ayat for surahs 2–114

                    elif current_ayat is not None:
                        part = clean_text(elem)
                        if part:
                            commentary.append(part)

    # Flush last ayat
    if current_ayat is not None and current_surah > 0:
        surahs.setdefault(current_surah, []).append({
            'sura': current_surah,
            'ayat': current_ayat,
            'text': build_text(current_verse, commentary),
        })

    return surahs


def main():
    os.makedirs('output', exist_ok=True)
    all_surahs: dict[int, list] = {}

    for epub_path, starting_surah in EPUB_FILES:
        print(f'Processing {epub_path} (starting surah {starting_surah})...')
        surahs = parse_epub(epub_path, starting_surah)
        for num, entries in surahs.items():
            all_surahs[num] = entries
        print(f'  Found surahs: {sorted(surahs.keys())}')

    for surah_num in sorted(all_surahs):
        entries = all_surahs[surah_num]
        out_path = f'output/{surah_num:03d}.json'
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)

    print(f'\nWrote {len(all_surahs)} JSON files.')
    if len(all_surahs) != 114:
        print(f'WARNING: expected 114 surahs, got {len(all_surahs)}')
        missing = set(range(1, 115)) - set(all_surahs.keys())
        if missing:
            print(f'Missing: {sorted(missing)}')


if __name__ == '__main__':
    main()
