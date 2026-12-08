# From a feature request to property-based tests

The Kiro example starts with a request for a discount calculator.

> I need a function that calculates the discount for a product. The discount percentage should be between 0 and 100. The function should return the final price after applying the discount. If the discount is invalid, it should raise an error.

The design also requires a non-negative original price. Each requirement leads to a property that can be checked across many inputs. [Implementation](demo_discount.py) · [Hypothesis tests](demo_discount_pbt.py)

| Requirement | Property to check | Example |
|---|---|---|
| Apply the percentage discount | For a valid price and discount, the final price equals `original_price * (1 - discount_percent / 100)`. | A price of 100 at 25% gives 75. |
| Include both ends of the discount range | A 0% discount preserves the price. A 100% discount gives zero. Increasing the discount cannot increase the final price. | At an original price of 50, a 100% discount gives 0. |
| Reject invalid inputs | A negative original price or a discount outside [0, 100] raises `ValueError`. | A discount of 101 raises an error. |

## Run the example

From `trace-eval/`, install the project's development dependencies and run the test module explicitly.

```bash
pip install -e ".[dev]"
pytest -q kiro-tests/demo_discount_pbt.py
```

The nine tests combine explicit boundary cases with generated prices and discounts. For example, the formula test compares the result for one input pair with the expected price. The monotonicity test compares two discounts on the same price and allows for floating-point rounding.
