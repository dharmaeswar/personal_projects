"""Demo: fit the seeded Treasury curve and print the strategy note."""

from rates.report import analyse, strategy_note

if __name__ == "__main__":
    result = analyse()
    print(strategy_note(result))
