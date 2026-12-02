from google import genai
from colorama import Fore
import os
from dotenv import load_dotenv
import time

load_dotenv()
api_key = os.getenv("API_KEY")
if not api_key:
    raise ValueError("API Key not found. Please check your .env file.")

client = genai.Client(api_key=api_key)
interaction = None
model = "gemma-4-26b-a4b-it"

while True:
    user_input = input(Fore.WHITE + ": ")

    if user_input.lower() == "end":
        break
    
    try:
        if interaction is None:
            interaction = client.interactions.create(
                model=model,
                input=user_input,
            )
        else:
            interaction = client.interactions.create(
                model=model,
                input=user_input,
                previous_interaction_id=interaction.id,
            )

        print(Fore.GREEN + "::\n", interaction.output_text, "\n::")
    except Exception as e:
        for attempt in range(5):
            try:
                interaction = client.interactions.create(
                    model=model,
                    input=user_input,
                    previous_interaction_id=interaction.id if interaction else None,
                )
                break
            except Exception as e:
                print(e)
                if "500" in str(e):
                    wait = 2 ** attempt
                    print(f"Retrying in {wait} seconds...")
                    time.sleep(wait)
                else:
                    raise
