-- Sushi restaurant ordering system. Run the entire script in MySQL 8.0.29+.
CREATE DATABASE IF NOT EXISTS sushi_ordering CHARACTER SET utf8mb4;
USE sushi_ordering;

CREATE TABLE IF NOT EXISTS customer (
    -- The primary key distinguishes customers who share a name.
    customer_id INT AUTO_INCREMENT PRIMARY KEY,
    customer_name VARCHAR(80) NOT NULL,
    table_number INT NOT NULL,
    customer_number INT NOT NULL DEFAULT 0,
    CONSTRAINT uq_customer_number UNIQUE (customer_number),
    CONSTRAINT chk_customer_number CHECK (customer_number > 0),
    CHECK (table_number > 0)
) ENGINE = InnoDB;

-- Staff see customer_number. Orders always reference the permanent customer_id.
CREATE TABLE IF NOT EXISTS sushi_customer_counter (
    counter_id TINYINT PRIMARY KEY,
    last_number INT NOT NULL,
    live_count INT NOT NULL,
    CHECK (counter_id = 1),
    CHECK (last_number >= 0 AND live_count >= 0)
) ENGINE = InnoDB;

DROP PROCEDURE IF EXISTS upgrade_sushi_customer_numbers;
DELIMITER $$
CREATE PROCEDURE upgrade_sushi_customer_numbers()
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = DATABASE() AND table_name = 'customer'
                     AND column_name = 'customer_number') THEN
        ALTER TABLE customer ADD COLUMN customer_number INT NULL;
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = DATABASE() AND table_name = 'customer'
                 AND column_name = 'customer_number' AND is_nullable = 'YES') THEN
        REPEAT
            UPDATE customer SET customer_number = customer_id
            WHERE customer_number IS NULL ORDER BY customer_id LIMIT 1000;
        UNTIL ROW_COUNT() < 1000 END REPEAT;
        ALTER TABLE customer
            MODIFY COLUMN customer_number INT NOT NULL DEFAULT 0,
            ADD CONSTRAINT uq_customer_number UNIQUE (customer_number),
            ADD CONSTRAINT chk_customer_number CHECK (customer_number > 0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM sushi_customer_counter WHERE counter_id = 1) THEN
        INSERT INTO sushi_customer_counter (counter_id, last_number, live_count)
        SELECT 1, COALESCE(MAX(customer_number), 0), COUNT(*) FROM customer;
    END IF;
END$$
DELIMITER ;
CALL upgrade_sushi_customer_numbers();
DROP PROCEDURE upgrade_sushi_customer_numbers;

DELIMITER $$
CREATE TRIGGER IF NOT EXISTS assign_sushi_customer_number
BEFORE INSERT ON customer FOR EACH ROW
BEGIN
    DECLARE previous_number INT DEFAULT NULL;
    SELECT last_number INTO previous_number FROM sushi_customer_counter WHERE counter_id = 1 FOR UPDATE;
    IF previous_number IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'The customer number counter is missing.';
    END IF;
    SET NEW.customer_number = previous_number + 1;
END$$

CREATE TRIGGER IF NOT EXISTS count_sushi_customer_insert
AFTER INSERT ON customer FOR EACH ROW
BEGIN
    UPDATE sushi_customer_counter
    SET last_number = NEW.customer_number, live_count = live_count + 1 WHERE counter_id = 1;
END$$

CREATE TRIGGER IF NOT EXISTS count_sushi_customer_delete
AFTER DELETE ON customer FOR EACH ROW
BEGIN
    -- Evaluate the old count before decrementing it. Both changes roll back with the delete.
    UPDATE sushi_customer_counter
    SET last_number = IF(live_count = 1, 0, last_number), live_count = live_count - 1
    WHERE counter_id = 1;
END$$

CREATE TRIGGER IF NOT EXISTS keep_sushi_customer_number
BEFORE UPDATE ON customer FOR EACH ROW
BEGIN
    IF NOT (NEW.customer_number <=> OLD.customer_number) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'An existing customer keeps their customer number.';
    END IF;
END$$
DELIMITER ;

CREATE TABLE IF NOT EXISTS food (
    food_id INT AUTO_INCREMENT PRIMARY KEY,
    food_name VARCHAR(100) NOT NULL,
    food_type VARCHAR(50) NOT NULL,
    price DECIMAL(8,2) NOT NULL,
    available BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_food_name_type UNIQUE (food_name, food_type),
    CHECK (price >= 0),
    CHECK (available IN (0, 1))
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS sushi_order (
    -- Foreign keys use order_id. Guests see the receipt number, order_number.
    order_id INT AUTO_INCREMENT PRIMARY KEY,
    customer_id INT NOT NULL,
    ordered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    gift VARCHAR(80) NOT NULL DEFAULT '',
    -- The insert trigger fills in the customer's table before checks run.
    delivery_table INT NOT NULL DEFAULT 0,
    delivery_status ENUM('Queued', 'Delivered') NOT NULL DEFAULT 'Queued',
    order_number INT NOT NULL DEFAULT 0,
    payment_status ENUM('Historical', 'Unpaid', 'Paid') NOT NULL DEFAULT 'Unpaid',
    INDEX ix_order_table_checkout (payment_status, delivery_table, order_id),
    CONSTRAINT uq_order_number UNIQUE (order_number),
    CONSTRAINT chk_order_number CHECK (order_number > 0),
    CONSTRAINT chk_order_delivery_table CHECK (delivery_table > 0),
    CONSTRAINT chk_order_gift CHECK (
        CHAR_LENGTH(gift) = 0 OR REGEXP_LIKE(gift, '[^[:space:]]')
    ),
    FOREIGN KEY (customer_id) REFERENCES customer (customer_id)
) ENGINE = InnoDB;

-- Upgrade existing orders once. The customer's current table is the only
-- destination available for orders recorded before delivery tracking.
DROP PROCEDURE IF EXISTS upgrade_sushi_delivery;
DELIMITER $$
CREATE PROCEDURE upgrade_sushi_delivery()
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                     AND column_name = 'delivery_table') THEN
        ALTER TABLE sushi_order
            ADD COLUMN delivery_table INT NOT NULL DEFAULT 0,
            ADD COLUMN delivery_status ENUM('Queued', 'Delivered') NOT NULL DEFAULT 'Queued';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM information_schema.table_constraints
                   WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                     AND constraint_name = 'chk_order_delivery_table') THEN
        REPEAT
            UPDATE sushi_order AS o
            SET delivery_table = (SELECT c.table_number FROM customer AS c
                                  WHERE c.customer_id = o.customer_id),
                delivery_status = 'Delivered'
            WHERE o.delivery_table = 0
            LIMIT 1000;
        UNTIL ROW_COUNT() < 1000 END REPEAT;
        ALTER TABLE sushi_order ADD CONSTRAINT chk_order_delivery_table
            CHECK (delivery_table > 0);
    END IF;
END$$
DELIMITER ;
CALL upgrade_sushi_delivery();
DROP PROCEDURE upgrade_sushi_delivery;

DROP PROCEDURE IF EXISTS upgrade_sushi_checkout;
DELIMITER $$
CREATE PROCEDURE upgrade_sushi_checkout()
BEGIN
    -- Orders from before table checkout have no payment record.
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                     AND column_name = 'payment_status') THEN
        ALTER TABLE sushi_order
            ADD COLUMN payment_status ENUM('Historical', 'Unpaid', 'Paid') NOT NULL DEFAULT 'Historical';
    END IF;

    -- Changing the default affects future inserts and preserves stored statuses.
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                 AND column_name = 'payment_status' AND column_default = 'Historical') THEN
        ALTER TABLE sushi_order ALTER COLUMN payment_status SET DEFAULT 'Unpaid';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM information_schema.statistics
                   WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                     AND index_name = 'ix_order_table_checkout') THEN
        ALTER TABLE sushi_order ADD INDEX ix_order_table_checkout (payment_status, delivery_table, order_id);
    END IF;
END$$
DELIMITER ;
CALL upgrade_sushi_checkout();
DROP PROCEDURE upgrade_sushi_checkout;

-- One counter shared by every dining table. Checkout and clear-all lock row 1.
CREATE TABLE IF NOT EXISTS sushi_order_counter (
    counter_id TINYINT PRIMARY KEY,
    last_number INT NOT NULL,
    CHECK (counter_id = 1),
    CHECK (last_number >= 0)
) ENGINE = InnoDB;

DROP PROCEDURE IF EXISTS upgrade_sushi_order_numbers;
DELIMITER $$
CREATE PROCEDURE upgrade_sushi_order_numbers()
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                     AND column_name = 'order_number') THEN
        ALTER TABLE sushi_order ADD COLUMN order_number INT NULL;
    END IF;

    -- A nullable column also records an interrupted upgrade. Only fill missing numbers.
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = DATABASE() AND table_name = 'sushi_order'
                 AND column_name = 'order_number' AND is_nullable = 'YES') THEN
        REPEAT
            UPDATE sushi_order SET order_number = order_id
            WHERE order_number IS NULL ORDER BY order_id LIMIT 1000;
        UNTIL ROW_COUNT() < 1000 END REPEAT;
        ALTER TABLE sushi_order
            MODIFY COLUMN order_number INT NOT NULL DEFAULT 0,
            ADD CONSTRAINT uq_order_number UNIQUE (order_number),
            ADD CONSTRAINT chk_order_number CHECK (order_number > 0);
    END IF;

    -- Initialize once; an ordinary deletion may have removed the highest receipt.
    IF NOT EXISTS (SELECT 1 FROM sushi_order_counter WHERE counter_id = 1) THEN
        INSERT INTO sushi_order_counter (counter_id, last_number)
        SELECT 1, COALESCE(MAX(order_number), 0) FROM sushi_order;
    END IF;
END$$
DELIMITER ;
CALL upgrade_sushi_order_numbers();
DROP PROCEDURE upgrade_sushi_order_numbers;

DELIMITER $$
CREATE TRIGGER IF NOT EXISTS set_order_delivery_table
BEFORE INSERT ON sushi_order
FOR EACH ROW
BEGIN
    DECLARE seat INT DEFAULT NULL;

    SELECT table_number INTO seat FROM customer
    WHERE customer_id = NEW.customer_id FOR SHARE;
    IF seat IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Select an existing customer.';
    END IF;
    SET NEW.delivery_table = seat;
END$$

CREATE TRIGGER IF NOT EXISTS keep_order_delivery_table
BEFORE UPDATE ON sushi_order
FOR EACH ROW
BEGIN
    IF NOT (NEW.delivery_table <=> OLD.delivery_table) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'The delivery table is set when the order is placed.';
    END IF;
END$$

CREATE TRIGGER IF NOT EXISTS set_sushi_order_number
BEFORE INSERT ON sushi_order
FOR EACH ROW
BEGIN
    DECLARE receipt_number INT;
    UPDATE sushi_order_counter SET last_number = last_number + 1 WHERE counter_id = 1;
    IF ROW_COUNT() <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'The order number counter is missing.';
    END IF;
    SELECT last_number INTO receipt_number FROM sushi_order_counter WHERE counter_id = 1;
    SET NEW.order_number = receipt_number;
END$$

CREATE TRIGGER IF NOT EXISTS keep_sushi_order_number
BEFORE UPDATE ON sushi_order
FOR EACH ROW
BEGIN
    IF NOT (NEW.order_number <=> OLD.order_number) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'An existing receipt keeps its order number.';
    END IF;
END$$
DELIMITER ;

-- Each slot holds one piece. A dish may occupy several slots in the same order.
CREATE TABLE IF NOT EXISTS order_piece (
    order_id INT NOT NULL,
    slot_no TINYINT NOT NULL,
    food_id INT NOT NULL,
    unit_price DECIMAL(8,2) NOT NULL DEFAULT 0.00,
    PRIMARY KEY (order_id, slot_no),
    CHECK (slot_no BETWEEN 1 AND 4),
    CHECK (unit_price >= 0),
    FOREIGN KEY (order_id) REFERENCES sushi_order (order_id),
    FOREIGN KEY (food_id) REFERENCES food (food_id)
) ENGINE = InnoDB;

DELIMITER $$
CREATE TRIGGER IF NOT EXISTS set_order_piece_price
BEFORE INSERT ON order_piece
FOR EACH ROW
BEGIN
    DECLARE menu_price DECIMAL(8,2) DEFAULT NULL;

    SELECT price INTO menu_price
    FROM food
    WHERE food_id = NEW.food_id AND available = TRUE
    FOR SHARE;

    IF menu_price IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This menu item is unavailable.';
    END IF;

    SET NEW.unit_price = menu_price;
END$$
DELIMITER ;

-- Seed all four tables together. The bill view is created after a successful
-- first installation; subsequent runs preserve even a deliberately emptied menu.
DROP PROCEDURE IF EXISTS install_sushi_samples;
DELIMITER $$
CREATE PROCEDURE install_sushi_samples()
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    IF NOT EXISTS (SELECT 1 FROM information_schema.views
                   WHERE table_schema = DATABASE() AND table_name = 'v_order_bill')
       AND NOT EXISTS (SELECT 1 FROM customer)
       AND NOT EXISTS (SELECT 1 FROM food)
       AND NOT EXISTS (SELECT 1 FROM sushi_order) THEN
        INSERT INTO customer (customer_id, customer_name, table_number) VALUES
            (1, 'Alex Chen', 1),
            (2, 'Jamie Park', 2),
            (3, 'Sam Lee', 3);

        INSERT INTO food (food_id, food_name, food_type, price, available) VALUES
            (1, 'Salmon Nigiri', 'Nigiri', 12.00, TRUE),
            (2, 'Cucumber Maki', 'Maki', 8.50, TRUE),
            (3, 'Tuna Nigiri', 'Nigiri', 14.00, TRUE),
            (4, 'Shrimp Temaki', 'Temaki', 15.00, FALSE);

        INSERT INTO sushi_order (order_id, customer_id, gift, delivery_status, payment_status) VALUES
            (1, 1, '', 'Delivered', 'Historical'),
            (2, 2, 'Sticker', 'Delivered', 'Historical'),
            (3, 3, '', 'Delivered', 'Historical');

        INSERT INTO order_piece (order_id, slot_no, food_id) VALUES
            (1, 1, 1), (1, 2, 1), (1, 3, 2),
            (2, 1, 2), (2, 2, 3),
            (3, 1, 1), (3, 2, 2), (3, 3, 3), (3, 4, 3);
    END IF;
    COMMIT;
END$$
DELIMITER ;
CALL install_sushi_samples();
DROP PROCEDURE install_sushi_samples;

CREATE OR REPLACE VIEW v_order_bill AS
SELECT o.order_id, c.customer_id, c.customer_name,
       COUNT(p.slot_no) AS total_pieces,
       COALESCE(SUM(p.unit_price), 0.00) AS bill_total,
       o.gift, o.ordered_at, o.delivery_table, o.delivery_status, o.order_number, c.customer_number,
       o.payment_status
FROM sushi_order AS o
JOIN customer AS c ON c.customer_id = o.customer_id
LEFT JOIN order_piece AS p ON p.order_id = o.order_id
GROUP BY o.order_id, c.customer_id, c.customer_name, o.gift, o.ordered_at,
         o.delivery_table, o.delivery_status, o.order_number, c.customer_number, o.payment_status;

CREATE OR REPLACE VIEW v_order_lines AS
SELECT p.order_id, f.food_id, f.food_name, p.unit_price,
       COUNT(*) AS quantity, SUM(p.unit_price) AS line_total
FROM order_piece AS p
JOIN food AS f ON f.food_id = p.food_id
GROUP BY p.order_id, f.food_id, f.food_name, p.unit_price;

CREATE TABLE IF NOT EXISTS sushi_admin (
    admin_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_ci NOT NULL,
    password_hash VARCHAR(200) NOT NULL,
    CONSTRAINT uq_sushi_admin_username UNIQUE (username),
    CONSTRAINT chk_sushi_admin_username CHECK (REGEXP_LIKE(username, '[^[:space:]]'))
) ENGINE = InnoDB;
