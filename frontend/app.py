"""Front-end API that routes user requests to catalog and order services."""

import os
from urllib.parse import quote

import requests
from flask import Flask, jsonify

CATALOG_URL = os.environ.get("CATALOG_URL", "http://127.0.0.1:5001").rstrip("/")
ORDER_URL = os.environ.get("ORDER_URL", "http://127.0.0.1:5002").rstrip("/")

app = Flask(__name__)


def forward_request(method, url):
    """Forward a request and return the upstream JSON and status code."""
    try:
        response = requests.request(method, url, timeout=10)
    except requests.RequestException:
        app.logger.exception("Could not reach a backend service")
        return jsonify({"error": "A backend service is unavailable"}), 503

    try:
        payload = response.json()
    except ValueError:
        app.logger.error("Backend service returned invalid JSON from %s", url)
        return jsonify({"error": "A backend service returned invalid JSON"}), 502

    return jsonify(payload), response.status_code


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "frontend"})


@app.get("/search/<path:topic>")
def search(topic):
    encoded_topic = quote(topic, safe="")
    app.logger.info("Searching catalog for topic: %s", topic)
    return forward_request("GET", f"{CATALOG_URL}/search/{encoded_topic}")


@app.get("/info/<int:item_number>")
def book_info(item_number):
    app.logger.info("Requesting catalog information for book %s", item_number)
    return forward_request("GET", f"{CATALOG_URL}/info/{item_number}")


@app.post("/purchase/<int:item_number>")
def purchase(item_number):
    app.logger.info("Forwarding purchase request for book %s", item_number)
    return forward_request("POST", f"{ORDER_URL}/purchase/{item_number}")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
