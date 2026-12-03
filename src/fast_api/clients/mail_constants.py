MAIL_QUEUE = "mail.send"
MAIL_DLQ = f"{MAIL_QUEUE}.dlq"
MAIL_DLX = "mail.dlx"
DELIVERY_LIMIT = 3
DEAD_LETTER_STRATEGY = "at-least-once"
