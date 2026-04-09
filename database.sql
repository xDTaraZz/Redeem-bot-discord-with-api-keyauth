CREATE DATABASE IF NOT EXISTS redeem_bot
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE redeem_bot;

CREATE TABLE IF NOT EXISTS claimed_keys (
    app_id     VARCHAR(64)      NOT NULL,
    key_value  VARCHAR(256)     NOT NULL,
    user_id    BIGINT UNSIGNED  NOT NULL,
    claimed_at TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (app_id, key_value)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;