"""Command-line client for the Bazar front-end API."""

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE_URL = os.environ.get("FRONTEND_URL", "http://127.0.0.1:8000").rstrip("/")


def call_api(method, path):
    request = Request(f"{BASE_URL}{path}", method=method)
    try:
        with urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        try:
            message = json.loads(error.read().decode("utf-8")).get("error", str(error))
        except (ValueError, AttributeError):
            message = str(error)
        print(f"Request failed ({error.code}): {message}", file=sys.stderr)
        raise SystemExit(1)
    except URLError as error:
        print(f"Could not reach the front-end service: {error.reason}", file=sys.stderr)
        raise SystemExit(1)
    except (TimeoutError, json.JSONDecodeError) as error:
        print(f"Could not read a valid response: {error}", file=sys.stderr)
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Use the Bazar bookstore service")
    commands = parser.add_subparsers(dest="command", required=True)

    search_parser = commands.add_parser("search", help="search books by topic")
    search_parser.add_argument("topic", help="for example: 'distributed systems'")

    info_parser = commands.add_parser("info", help="show a book's price and stock")
    info_parser.add_argument("item_number", type=int)

    purchase_parser = commands.add_parser("purchase", help="buy a book by item number")
    purchase_parser.add_argument("item_number", type=int)

    args = parser.parse_args()

    if args.command == "search":
        topic = quote(args.topic, safe="")
        items = call_api("GET", f"/search/{topic}")
        print(f"Books in {args.topic}:")
        if not items:
            print("  No books found.")
        for item in items:
            print(f"  {item['id']}: {item['title']}")

    elif args.command == "info":
        book = call_api("GET", f"/info/{args.item_number}")
        print(f"{book['title']} (item {args.item_number})")
        print(f"  Price: {book['price']}")
        print(f"  In stock: {book['quantity']}")

    else:
        order = call_api("POST", f"/purchase/{args.item_number}")
        print(f"Purchase successful: {order['title']}")
        print(f"  Order ID: {order['order_id']}")
        print(f"  Price: {order['price']}")
        print(f"  Remaining stock: {order['remaining_stock']}")


if __name__ == "__main__":
    main()
