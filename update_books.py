#!/usr/bin/env python3
"""Update books.json with results from the Google Books API."""
import json
import os
import sys
import time
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen, Request

SEARCH_TERMS = ['formula 1 racing', 'le mans motorsport', 'rally racing', 'motor racing history']
OUTPUT = Path(__file__).with_name('books.json')


def get_results(term, api_key):
    query = urlencode({'q': term, 'orderBy': 'newest', 'printType': 'books', 'maxResults': 40, 'key': api_key})
    url = 'https://www.googleapis.com/books/v1/volumes?' + query
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'MotorsportBooks/1.0'}), timeout=30) as response:
                return json.load(response).get('items', [])
        except HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** (attempt + 1))
                continue
            raise RuntimeError(f'Google Books API returned HTTP {e.code}') from e
        except (URLError, TimeoutError) as e:
            if attempt < 2:
                time.sleep(2 ** (attempt + 1))
                continue
            raise RuntimeError(f'Google Books network error: {e}') from e


def parse_book(item, today):
    info = item.get('volumeInfo', {})
    title = info.get('title', '').strip()
    if not title or not item.get('id'):
        return None
    identifiers = info.get('industryIdentifiers', [])
    isbn = next((i.get('identifier', '') for kind in ('ISBN_13', 'ISBN_10') for i in identifiers if i.get('type') == kind), '')
    authors = info.get('authors') or []
    search = isbn or (title + ' ' + ' '.join(authors))
    return {
        'id': 'google:' + item['id'], 'title': title, 'authors': authors,
        'published_date': info.get('publishedDate', ''), 'publisher': info.get('publisher', ''),
        'isbn': isbn, 'cover': (info.get('imageLinks') or {}).get('thumbnail', '').replace('http://', 'https://'),
        'google_books_url': info.get('infoLink', ''),
        'amazon_uk_url': 'https://www.amazon.co.uk/s?' + urlencode({'k': search, 'i': 'stripbooks'}),
        'first_seen': today,
    }


def main():
    key = os.environ.get('GOOGLE_BOOKS_API_KEY', '').strip()
    if not key:
        sys.exit('Missing GOOGLE_BOOKS_API_KEY secret')
    try:
        previous_data = json.loads(OUTPUT.read_text(encoding='utf-8')) if OUTPUT.exists() else {}
        previous = {book['id']: book for book in previous_data.get('books', [])}
        today = date.today().isoformat()
        found = {}
        for term in SEARCH_TERMS:
            results = get_results(term, key)
            print(f'{term}: {len(results)} results')
            for item in results:
                book = parse_book(item, today)
                if book:
                    if book['id'] in previous:
                        book['first_seen'] = previous[book['id']].get('first_seen', today)
                    found[book['id']] = book
        merged = {**previous, **found}
        books = sorted(merged.values(), key=lambda b: (b.get('published_date', ''), b.get('title', '')), reverse=True)
        data = {'updated': today, 'new_this_run': sum(k not in previous for k in found), 'books': books}
        temp = OUTPUT.with_suffix('.tmp')
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temp.replace(OUTPUT)
        print(f'Saved {len(books)} books; {data["new_this_run"]} newly discovered')
    except (RuntimeError, ValueError, KeyError, OSError) as exc:
        sys.exit(f'Update failed without overwriting catalogue: {exc}')


if __name__ == '__main__':
    main()
