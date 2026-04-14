#hey
#broooo
#there is bug


"""
Sample Python App for Git Testing
Author: Yogesh
"""

import datetime


def greet(name: str) -> str:
    """Return a greeting message."""
    return f"Hello, {name}! 👋"


def get_current_time() -> str:
    """Return current date and time."""
    now = datetime.datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S")


def add_numbers(a: int, b: int) -> int:
    """Return sum of two numbers."""
    return a + b


def main():
    print("=== Sample Python App ===")

    name = input("Enter your name: ")
    print(greet(name))

    print(f"Current Time: {get_current_time()}")

    x = int(input("Enter first number: "))
    y = int(input("Enter second number: "))
    print(f"Sum: {add_numbers(x, y)}")


if __name__ == "__main__":
    main()

#comment for testing
#hey bro