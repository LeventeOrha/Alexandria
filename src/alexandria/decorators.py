import functools
import inspect
import traceback
import json
from datetime import datetime

def error_handler(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        # Bind positional args to their parameter names
        bound = inspect.signature(func).bind(*args, **kwargs)
        bound.apply_defaults() # Include default values too
        try:
            return func(*args, **kwargs)
        except:
            save_name = f"./logs/{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
            args_to_log = {k: v for k, v in bound.arguments.items() if k != "self"}
            with open(save_name, "wt", encoding="utf-8") as out:
                out.write("Error occured:\n")
                msg = traceback.format_exc()
                out.write(msg + "\n")
                out.write(f"Function called: {func.__name__}() with arguments:\n")
                out.write(json.dumps(args_to_log, indent=4, ensure_ascii=False, default=str))
            raise
    return wrapper

def error_handler_class(cls):
    for name, attr in list(vars(cls).items()):
        if callable(attr) and not name.startswith("__"): # Escaping constructors...
            setattr(cls, name, error_handler(attr))
    return cls

if __name__ == "__main__":
    @error_handler
    def add(a: int | float, b: int | float):
        return a + b
    print(add([1],2))