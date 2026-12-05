class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

def require(condition, status, message):
    if not condition:
        raise Problem(status, message)

def field(body, key, maximum, minimum=1, strip=True):
    value = body.get(key)
    require(isinstance(value, str), 400, f"Enter a valid {key}.")
    if strip:
        value = value.strip()
    require(minimum <= len(value) <= maximum, 400, f"{key.capitalize()} needs {minimum}–{maximum} characters.")
    return value
