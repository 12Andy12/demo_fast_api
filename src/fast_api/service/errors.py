class DomainError(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class InvalidWalletName(DomainError):
    def __init__(self) -> None:
        super().__init__("Wallet name can not be empty")


class WalletNotFound(DomainError):
    def __init__(self, wallet_name: str) -> None:
        super().__init__(f"Wallet '{wallet_name}' not found")


class WalletAlreadyExists(DomainError):
    def __init__(self, wallet_name: str) -> None:
        super().__init__(f"Wallet '{wallet_name}' already exists")


class InsufficientFunds(DomainError):
    def __init__(self, wallet_name: str) -> None:
        super().__init__(f"Insufficient funds on wallet '{wallet_name}'")


class SameWalletTransfer(DomainError):
    def __init__(self) -> None:
        super().__init__("Can not transfer to the same wallet")


class InvalidAvatar(DomainError):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)


class AvatarNotFound(DomainError):
    def __init__(self) -> None:
        super().__init__("Аватар не найден")


class StorageUnavailable(DomainError):
    def __init__(self) -> None:
        super().__init__("Хранилище файлов недоступно")


class PeerNotFound(DomainError):
    def __init__(self) -> None:
        super().__init__("Пользователь не найден")


class ChatWithSelf(DomainError):
    def __init__(self) -> None:
        super().__init__("Нельзя начать чат с собой")


class ConversationNotFound(DomainError):
    def __init__(self) -> None:
        super().__init__("Диалог не найден")


class EmptyMessage(DomainError):
    def __init__(self) -> None:
        super().__init__("Сообщение не может быть пустым")


class MessageTooLong(DomainError):
    def __init__(self) -> None:
        super().__init__("Сообщение слишком длинное")


class MessageNotFound(DomainError):
    def __init__(self) -> None:
        super().__init__("Сообщение не найдено")
