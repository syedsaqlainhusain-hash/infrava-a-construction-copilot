-- Telegram as a site channel.
--
-- Telegram identifies a person by a numeric account id, not a phone number.
-- They link the two once, by tapping "Share my number" in the bot, and this
-- table remembers it. Like phone_directory it is read before the company is
-- known, so it sits outside the tenant policies and holds only the mapping.
--
-- The phone is stored and compared with phone_directory on every lookup, so
-- changing or removing someone's number in Infrava ends their Telegram access
-- at once, without anything here having to be cleaned up.
CREATE TABLE IF NOT EXISTS telegram_links (
    telegram_user_id bigint PRIMARY KEY,
    user_id          uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    phone            text NOT NULL,
    linked_at        timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE site_updates DROP CONSTRAINT IF EXISTS site_updates_channel_check;
ALTER TABLE site_updates ADD CONSTRAINT site_updates_channel_check
    CHECK (channel IN ('whatsapp', 'telegram', 'web', 'email'));
