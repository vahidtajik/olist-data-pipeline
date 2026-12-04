# Use case: one MongoDB document per order

## Business problem

In PostgreSQL the data of one order is spread over several normalized tables. To show a complete order (status, customer, items, payments, reviews) a query has to JOIN five to seven tables. This is correct for analytics, but it is a lot of work for a very common read: "give me everything about order X". This project builds a read-optimized copy of the orders in MongoDB to serve that kind of lookup.

## Source tables (PostgreSQL)

- `orders` (the base of each document) and `customers`
- `order_items`, joined with `products` (and the category translation) and `sellers`
- `order_payments`
- `order_reviews`

PostgreSQL stays the source of truth. MongoDB is a derived read model: it is designed to be deleted and rebuilt from PostgreSQL at any time by an idempotent ETL. The geolocation data is not copied.

## Why one document per order

An order is always read as a whole. Its items, payments and reviews have no meaning without it and are almost never queried on their own. One document per order (with `_id` = `order_id`) matches this access pattern, so a full order lookup becomes a single read by `_id` instead of several JOINs.

## Why embedding is safe

Embedding arrays inside a document is only safe when the arrays are small and bounded. This was checked on the real data:

- Items per order: 98,666 orders have items, maximum 21, average 1.14.
- Reviews per order: 98,673 orders have reviews, maximum 3, average 1.01.
- Payments per order: 99,440 orders have payments, maximum 29, average 1.04.

These arrays stay far below MongoDB's 16 MB document limit. Orders without items (775), without payments (1) or without reviews (768) get an empty array.

## Limitations

- Product and seller data are snapshots. If they change later in PostgreSQL, existing documents are not updated until the ETL is run again.
- Some data is duplicated (for example the category name is repeated in every item). This is accepted for faster reads.
- Cross-order analytics such as monthly revenue are a natural fit for PostgreSQL. Whether MongoDB's aggregation pipeline is competitive for them is measured later in this project, not assumed.
- There is no live synchronization. The copy is only as fresh as the last ETL run.
