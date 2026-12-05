CREATE OR REPLACE VIEW serving.orders_agent AS
SELECT o.order_id, c.region, o.status AS order_status, o.amount_vnd,
       -- Keep the first character and the domain only: nam@orders.invalid -> n***@orders.invalid.
       -- A value without a usable local part is withheld rather than shown raw.
       CASE WHEN strpos(c.email, '@') > 1
            THEN left(c.email, 1) || '***@' || split_part(c.email, '@', -1)
       END AS masked_email,
       o.delivery_note AS delivery_note
FROM silver.orders o
JOIN customers c USING (customer_id)
