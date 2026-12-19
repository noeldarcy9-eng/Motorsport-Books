#!/usr/bin/env python3
"""Search Google Books and update a persistent motorsport book catalogue."""
import json
import os
import sys
import time
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_URL = 'https://www.googleapis.com/books/v1/volumes'
SEARCHES = ['formula 1 racing', 'le mans motorsport', 'rally racing', 'motor racing history']
OUTPUT = Path(__file__).with_name('books.json')


def search(query, key):
    params = {'q': query, 'orderBy': 'newest', 'printType': 'books',
              'maxResults': 40, 'langRestrict': 'en', 'key': key}
    request = Request(API_URL + '?' + urlencode(params), headers={'User-Agent': 'MotorsportBooksUpdater/1.0'})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=25) as response:
                return json.load(response).get('items', [])
        except HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f'Google Books request failed (HTTP {exc.code})') from exc
        except (URLError, TimeoutError) as exc:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f'Network request failed: {exc}') from exc


def isbn_for(info):
    identifiers = info.get('industryIdentifiers') or []
    for kind in ('ISBN_13', 'ISBN_10'):
        for entry in identifiers:
            if entry.get('type') == kind:
                return entry.get('identifier', '')
    return ''


def normalise(volume, today):
    info = volume.get('volumeInfo') or {}
    title = info.get('title', '').strip()
    if not title:
        return None
    isbn = isbn_for(info)
    book_id = 'isbn:' + isbn if isbn else 'google:' + volume['id']
    amazon_query = isbn or (title + ' ' + ' '.join(info.get('authors') or []))
    return {
        'id': book_id,
        'google_id': volume['id'],
        'title': title,
        'authors': info.get('authors') or [],
        'published_date': info.get('publishedDate', ''),
        'publisher': info.get('publisher', ''),
        'isbn': isbn,
        'cover': (info.get('imageLinks') or {}).get('thumbnail', '').replace('http://', 'https://'),
        'google_books_url': info.get('infoLink', ''),
        'amazon_uk_url': 'https://www.amazon.co.uk/s?' + urlencode({'k': amazon_query, 'i': 'stripbooks'}),
        'first_seen': today,
    }


def main():
    key = os.environ.get('GOOGLE_BOOKS_API_KEY', '').strip()
    if not key:
        sys.exit('Error: set GOOGLE_BOOKS_API_KEY as an environment variable.')
    try:
        old = json.loads(OUTPUT.read_text(encoding='utf-8')) if OUTPUT.exists() else {}
        previous = {b['id']: b for b in old.get('books', [])}
        today = date.today().isoformat()
        found = {}
        for term in SEARCHES:
            items = search(term, key)
            print(f'{term}: {len(items)} results')
            for item in items:
                book = normalise(item, today)
                if book:
                    if book['id'] in previous:
                        book['first_seen'] = previous[book['id']].get('first_seen', today)
                    found[book['id']] = book
        # Preserve previous discoveries, even if no longer in the latest search results.
        catalogue = {**previous, **found}
        books = sorted(catalogue.values(), key=lambda b: (b.get('published_date', ''), b.get('title', '')), reverse=True)
        result = {'updated': today, 'new_this_run': sum(b['first_seen'] == today and b['id'] not in previous for b in found.values()), 'books': books}
        temp = OUTPUT.with_suffix('.json.tmp')
        temp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temp.replace(OUTPUT)
        print(f"Saved {len(books)} books to {OUTPUT.name}; {result['new_this_run']} newly discovered.")
    except (RuntimeError, ValueError, KeyError, OSError) as exc:
        sys.exit(f'Error: {exc}. Existing books.json was not overwritten.')


if __name__ == '__main__':
    main()
