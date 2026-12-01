-- MySQL Workbench, MySQL Server 8.0.31 or later.
-- Run sushi_schema.sql first. Run each SELECT separately to see its result.
USE sushi_ordering;

-- IN: show the nigiri and maki dishes that can be ordered.
SELECT food_name, food_type, price
FROM food
WHERE available = 1 AND food_type IN ('Nigiri', 'Maki')
ORDER BY food_type, price, food_id;

-- BETWEEN: find dishes priced from 8.50 through 12.00, inclusive.
SELECT food_name, price
FROM food
WHERE price BETWEEN 8.50 AND 12.00
ORDER BY price, food_id;

-- LIKE: search the menu for a dish with "Salmon" anywhere in its name.
SELECT food_name, price, available
FROM food
WHERE food_name LIKE '%Salmon%'
ORDER BY food_name, food_id;

-- UNION: list dishes that are available today or have been ordered before.
SELECT food_id FROM food WHERE available = 1
UNION
SELECT food_id FROM order_piece
ORDER BY food_id;

-- INTERSECT: find previously ordered dishes that can still be ordered.
SELECT food_id FROM food WHERE available = 1
INTERSECT
SELECT food_id FROM order_piece
ORDER BY food_id;

-- EXCEPT: find menu items that have never been ordered (set difference).
SELECT food_id FROM food
EXCEPT
SELECT food_id FROM order_piece
ORDER BY food_id;

-- INNER JOIN: print the customer, item and price paid for each piece.
SELECT o.order_number, c.customer_name, p.slot_no, f.food_name, p.unit_price
FROM sushi_order AS o
JOIN customer AS c ON c.customer_id = o.customer_id
JOIN order_piece AS p ON p.order_id = o.order_id
JOIN food AS f ON f.food_id = p.food_id
ORDER BY o.order_number, p.slot_no;

-- Outer join 1: list every registered customer and any orders they placed.
SELECT c.customer_number, c.customer_name, c.table_number, o.order_number, o.ordered_at
FROM customer AS c
LEFT JOIN sushi_order AS o ON o.customer_id = c.customer_id
ORDER BY c.customer_number, o.order_number;

-- Outer join 2: count pieces sold for each dish, including zero sales.
SELECT f.food_id, f.food_name, COUNT(p.slot_no) AS pieces_sold
FROM food AS f
LEFT JOIN order_piece AS p ON p.food_id = f.food_id
GROUP BY f.food_id, f.food_name
ORDER BY pieces_sold DESC, f.food_id;

-- Outer join 3: show the bill for every order, including empty orders.
SELECT o.order_number, COALESCE(SUM(p.unit_price), 0.00) AS bill_total
FROM sushi_order AS o
LEFT JOIN order_piece AS p ON p.order_id = o.order_id
GROUP BY o.order_id, o.order_number
ORDER BY o.order_number;

-- Outer join 4: show which dish occupies the fourth slot, if it is used.
SELECT o.order_number, f.food_name AS fourth_piece
FROM sushi_order AS o
LEFT JOIN order_piece AS p ON p.order_id = o.order_id AND p.slot_no = 4
LEFT JOIN food AS f ON f.food_id = p.food_id
ORDER BY o.order_number;

-- Outer join 5: show each sold-out dish alongside any orders that used it.
SELECT f.food_id, f.food_name, o.order_number, p.slot_no
FROM order_piece AS p
RIGHT JOIN food AS f ON f.food_id = p.food_id
LEFT JOIN sushi_order AS o ON o.order_id = p.order_id
WHERE f.available = 0
ORDER BY f.food_id, o.order_number, p.slot_no;

-- Subquery 1: find available dishes priced below the available menu average.
SELECT food_id, food_name, price
FROM food
WHERE available = 1
  AND price < (SELECT AVG(price) FROM food WHERE available = 1)
ORDER BY price, food_id;

-- Subquery 2: find customers who have tried nigiri.
SELECT c.customer_number, c.customer_name
FROM customer AS c
WHERE EXISTS (
    SELECT 1
    FROM sushi_order AS o
    JOIN order_piece AS p ON p.order_id = o.order_id
    JOIN food AS f ON f.food_id = p.food_id
    WHERE o.customer_id = c.customer_id AND f.food_type = 'Nigiri'
)
ORDER BY c.customer_number;

-- Subquery 3: find the most expensive piece on each order, including ties.
SELECT o.order_number, p.slot_no, f.food_name, p.unit_price
FROM order_piece AS p
JOIN sushi_order AS o ON o.order_id = p.order_id
JOIN food AS f ON f.food_id = p.food_id
WHERE p.unit_price = (
    SELECT MAX(other_piece.unit_price)
    FROM order_piece AS other_piece
    WHERE other_piece.order_id = p.order_id
)
ORDER BY o.order_number, p.slot_no;

-- GROUP BY with HAVING 1: find dishes with at least three pieces sold.
SELECT f.food_id, f.food_name, COUNT(*) AS pieces_sold
FROM food AS f
JOIN order_piece AS p ON p.food_id = f.food_id
GROUP BY f.food_id, f.food_name
HAVING COUNT(*) >= 3
ORDER BY pieces_sold DESC, f.food_id;

-- GROUP BY with HAVING 2: list customers whose combined bills reach 30.00.
SELECT c.customer_number, c.customer_name, SUM(p.unit_price) AS total_spent
FROM customer AS c
JOIN sushi_order AS o ON o.customer_id = c.customer_id
JOIN order_piece AS p ON p.order_id = o.order_id
GROUP BY c.customer_id, c.customer_number, c.customer_name
HAVING SUM(p.unit_price) >= 30.00
ORDER BY total_spent DESC, c.customer_number;

-- Cursor: build the sold-out list a server can read to a guest.
-- Run this entire procedure definition together in Workbench.
DELIMITER $$
CREATE PROCEDURE IF NOT EXISTS report_sold_out_food()
READS SQL DATA
SQL SECURITY INVOKER
BEGIN
    DECLARE finished BOOLEAN DEFAULT FALSE;
    DECLARE dish_name TEXT;
    DECLARE dish_list LONGTEXT DEFAULT NULL;
    DECLARE sold_out CURSOR FOR
        SELECT food_name FROM food WHERE available = 0 ORDER BY food_name, food_id;
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET finished = TRUE;

    OPEN sold_out;
    read_dishes: LOOP
        FETCH sold_out INTO dish_name;
        IF finished THEN
            LEAVE read_dishes;
        END IF;
        SET dish_list = CONCAT_WS(', ', dish_list, dish_name);
    END LOOP;
    CLOSE sold_out;

    SELECT COALESCE(dish_list, 'No sold-out dishes') AS sold_out_dishes;
END$$
DELIMITER ;

CALL report_sold_out_food();
