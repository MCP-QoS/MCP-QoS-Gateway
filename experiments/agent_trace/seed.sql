-- Deterministic support-desk data for agent trace recording (no random(), so reruns match).
CREATE TABLE customers (id INT PRIMARY KEY, name TEXT NOT NULL, region TEXT NOT NULL, plan TEXT NOT NULL);
CREATE TABLE orders (id INT PRIMARY KEY, customer_id INT NOT NULL REFERENCES customers(id),
                     status TEXT NOT NULL, amount_cents INT NOT NULL, created_at DATE NOT NULL);
CREATE TABLE tickets (id INT PRIMARY KEY, customer_id INT NOT NULL REFERENCES customers(id),
                      priority TEXT NOT NULL, state TEXT NOT NULL, subject TEXT NOT NULL);
INSERT INTO customers SELECT g, 'customer_' || g,
  (ARRAY['north','south','east','west'])[1 + (hashint4(g) & 3)],
  (ARRAY['free','pro','enterprise'])[1 + (hashint4(g + 7000) & 1023) % 3]
  FROM generate_series(1, 2000) g;
INSERT INTO orders SELECT g, 1 + (hashint4(g) & 1048575) % 2000,
  (ARRAY['paid','pending','refunded','failed'])[1 + (hashint4(g + 1000000) & 3)],
  500 + (hashint4(g + 2000000) & 65535), DATE '2026-01-01' + (hashint4(g + 3000000) & 255)
  FROM generate_series(1, 200000) g;
INSERT INTO tickets SELECT g, 1 + (hashint4(g + 9) & 1048575) % 2000,
  (ARRAY['low','medium','high','urgent'])[1 + (hashint4(g + 4000000) & 3)],
  (ARRAY['open','closed'])[1 + (hashint4(g + 5000000) & 1)],
  (ARRAY['login problem','billing question','slow dashboard','export failure'])[1 + (hashint4(g + 6000000) & 3)]
  FROM generate_series(1, 20000) g;
ANALYZE;
-- The model writes its own SQL, so it connects as an unprivileged, read-only role.
CREATE ROLE agent_ro LOGIN NOSUPERUSER;
GRANT SELECT ON customers, orders, tickets TO agent_ro;
ALTER ROLE agent_ro SET statement_timeout = '20s';
ALTER ROLE agent_ro SET default_transaction_read_only = on;
