-- Adds a 2,000,000-row message history for the heavy suite. Deterministic. Indexed on
-- ticket_id, as an ORM would do; no full-text index, so text search scans the table.
CREATE TABLE messages (id INT PRIMARY KEY, ticket_id INT NOT NULL, sender TEXT NOT NULL,
                       body TEXT NOT NULL, sent_at TIMESTAMP NOT NULL);
INSERT INTO messages SELECT g, 1 + (hashint4(g + 11) & 1048575) % 20000,
  CASE WHEN g % 2 = 0 THEN 'customer' ELSE 'agent_' || (1 + (hashint4(g + 12) & 1023) % 40) END,
  'Hello, following up on this request. '
    || CASE hashint4(g + 13) & 4095 WHEN 0 THEN 'I see a duplicate charge. ' WHEN 1 THEN 'We had data loss. '
         WHEN 2 THEN 'Please cancel my account. ' ELSE 'The details are below. ' END
    || 'Reference ' || md5(g::text) || '. Thank you for looking into it.',
  TIMESTAMP '2026-01-01' + (hashint4(g + 14) & 255) * INTERVAL '1 day' + (g % 86400) * INTERVAL '1 second'
  FROM generate_series(1, 2000000) g;
CREATE INDEX messages_ticket ON messages (ticket_id);
GRANT SELECT ON messages TO agent_ro;
VACUUM ANALYZE messages;
