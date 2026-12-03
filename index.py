from datetime import datetime
import json
import os
from pathlib import Path
import time
from colorama import Fore, init
from dotenv import load_dotenv
from google import genai

init(autoreset=True)
load_dotenv()

api_key = os.getenv("API_KEY")
if not api_key:
    raise ValueError("API Key not found. Please check your .env file.")

client = genai.Client(api_key=api_key)
model = "gemma-4-26b-a4b-it"
CHATS_DIR = Path("chats")
CHATS_DIR.mkdir(exist_ok=True)


def list_chats() -> list[Path]:
    return sorted(
        CHATS_DIR.glob("*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def save_chat(chat_path: Path, messages: list[dict], last_interaction_id: str | None) -> None:
    payload = {
        "model": model,
        "updated_at": datetime.now().isoformat(),
        "last_interaction_id": last_interaction_id,
        "messages": messages,
    }
    chat_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def print_chat_menu(chats: list[Path]) -> None:
    print(Fore.CYAN + "\n=== Менеджер чатов ===")
    print("0. Создать новый чат")
    for idx, path in enumerate(chats, start=1):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            count = len(data.get("messages", []))
            updated = data.get("updated_at", "")[:19].replace("T", " ")
        except Exception:
            count, updated = 0, "ошибка чтения"
        print(f"{idx}. {path.stem} ({count} сообщ., {updated})")
    print(Fore.CYAN + "Подсказка: введите 'd <номер>' для удаления чата (например: d 2).")


def choose_chat() -> tuple[Path, list[dict], str | None]:
    while True:
        chats = list_chats()
        print_chat_menu(chats)

        choice = input(Fore.WHITE + "Выберите номер чата (или Enter для нового): ").strip().lower()
        if choice == "" or choice == "0":
            name = input(Fore.WHITE + "Название чата (Enter — по дате): ").strip()
            safe_name = "".join(c for c in name if c.isalnum() or c in (" ", "-", "_")).strip()
            if not safe_name:
                safe_name = f"chat_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            chat_path = CHATS_DIR / f"{safe_name}.json"
            save_chat(chat_path, [], None)
            return chat_path, [], None

        parts = choice.split()
        if len(parts) == 2 and parts[0] in ("d", "del", "delete") and parts[1].isdigit():
            target_idx = int(parts[1])
            if 1 <= target_idx <= len(chats):
                target_path = chats[target_idx - 1]
                confirm = input(
                    Fore.YELLOW + f"Удалить чат '{target_path.stem}'? (y/n): "
                ).strip().lower()
                if confirm in ("y", "yes", "д", "да"):
                    try:
                        target_path.unlink(missing_ok=True)
                        print(Fore.GREEN + f"Чат '{target_path.stem}' удалён.")
                    except Exception as e:
                        print(Fore.RED + f"Не удалось удалить чат: {e}")
                else:
                    print(Fore.CYAN + "Удаление отменено.")
                continue
            print(Fore.RED + "Некорректный номер чата для удаления.")
            continue

        if choice.isdigit() and 1 <= int(choice) <= len(chats):
            chat_path = chats[int(choice) - 1]
            data = json.loads(chat_path.read_text(encoding="utf-8"))
            messages = data.get("messages", [])
            last_id = data.get("last_interaction_id")

            print(Fore.YELLOW + f"\n--- Загружен чат: {chat_path.stem} ---")
            for msg in messages:
                if msg["role"] == "user":
                    print(Fore.WHITE + f": {msg['text']}")
                else:
                    print(Fore.GREEN + "::\n", Fore.GREEN + msg["text"], Fore.GREEN + "\n::")
            print(Fore.YELLOW + "--- Конец истории ---\n")
            return chat_path, messages, last_id

        print(Fore.RED + "Некорректный выбор. Попробуйте снова.")


def build_fallback_prompt(messages: list[dict], new_input: str) -> str:
    history_lines = []
    for msg in messages:
        role = "User" if msg["role"] == "user" else "Assistant"
        history_lines.append(f"{role}: {msg['text']}")
    history_lines.append(f"User: {new_input}")
    return "\n\n".join(history_lines)


def send_with_retry(prompt_text: str, prev_id: str | None):
    for attempt in range(5):
        try:
            if prev_id is None:
                return client.interactions.create(
                    model=model,
                    input=prompt_text,
                )
            return client.interactions.create(
                model=model,
                input=prompt_text,
                previous_interaction_id=prev_id,
            )
        except Exception as e:
            print(Fore.RED + str(e))
            if "500" in str(e) and attempt < 4:
                wait = 2 ** attempt
                print(Fore.YELLOW + f"Retrying in {wait} seconds...")
                time.sleep(wait)
            else:
                raise


chat_path, messages, last_interaction_id = choose_chat()
print(Fore.CYAN + "Команды: 'end' — выход, '/switch' — сменить или загрузить другой чат.\n")

while True:
    user_input = input(Fore.WHITE + ": ")

    if user_input.lower() == "end":
        save_chat(chat_path, messages, last_interaction_id)
        break

    if user_input.strip().lower() == "/switch":
        save_chat(chat_path, messages, last_interaction_id)
        chat_path, messages, last_interaction_id = choose_chat()
        continue

    try:
        interaction = send_with_retry(user_input, last_interaction_id)
    except Exception:
        # Если сохранённый previous_interaction_id больше не валиден на сервере,
        # пробуем продолжить, передав накопленную историю одним промптом.
        if last_interaction_id is not None and messages:
            print(Fore.YELLOW + "Не удалось продолжить по interaction_id, восстанавливаю контекст из истории...")
            fallback_prompt = build_fallback_prompt(messages, user_input)
            interaction = send_with_retry(fallback_prompt, None)
        else:
            raise

    reply_text = interaction.output_text or ""
    last_interaction_id = interaction.id

    messages.append({"role": "user", "text": user_input})
    messages.append({"role": "assistant", "text": reply_text})
    save_chat(chat_path, messages, last_interaction_id)

    print(Fore.GREEN + "::\n", Fore.GREEN + reply_text, Fore.GREEN + "\n::")
