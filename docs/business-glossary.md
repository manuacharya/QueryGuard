# Retail business glossary

Use USD and the date the order was placed for sales reporting. For return activity reporting, use the date the return was received. Use the selling branch’s region for sales attribution. Returns can occur after the order year closes. As-of reports count returns received through the reference date.

| Metric | Definition |
| --- | --- |
| Net merchandise revenue | On completed orders, sum checkout line totals after discounts and subtract the value of returned units at the same effective unit price. Round both the sold and returned line amounts independently to cents. |
| Gross profit | Net merchandise revenue less the checkout unit cost of merchandise retained by customers. Returned units reverse merchandise cost. Shipping, taxes and overhead are excluded. |
| Average order value | Net merchandise revenue divided by the number of completed orders. Fully returned completed orders count in the denominator. |
| Return rate | The percentage of completed orders with at least one returned line. Count each order once. Unit return rate instead divides returned units by sold units on completed orders. |
| Repeat customers | Customers with at least two completed orders in the requested time window. |
| Sales contribution | Group net revenue as a percentage of total net revenue in the same scope. |
| Order status | Completed orders contribute to sales and returns. Cancelled orders appear in explicitly requested order counts and cancellation analysis. |

Use `orders` for transaction counts, `order_items` for line calculations, and `returns` for returned units. A return can be partial. `payments` records one pre-return captured payment per completed order. Aggregate line data to order grain before joining payment totals.
