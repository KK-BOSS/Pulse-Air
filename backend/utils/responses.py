"""Helpers that produce a consistent JSON response format."""
from flask import jsonify


def success(data=None, message: str = "OK", status: int = 200):
    """Success envelope: {"success": true, "message": "...", "data": ...}"""
    return jsonify({"success": True, "message": message, "data": data}), status


def error(code: str, message: str, status: int = 400, details=None):
    """Error envelope: {"success": false, "error": {"code", "message", "details"}}"""
    body = {"success": False, "error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return jsonify(body), status
