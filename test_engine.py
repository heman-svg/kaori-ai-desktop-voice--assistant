import os
from core.engine import CommandEngine

def main():
    commands_path = os.path.join(os.path.dirname(__file__), 'config', 'commands.json')
    settings_path = os.path.join(os.path.dirname(__file__), 'config', 'settings.yaml')
    engine = CommandEngine(commands_path, settings_path)
    
    print("--- Jarvis Command Engine Test Mode ---")
    print("Type your command below (or 'exit' to quit):")
    
    while True:
        user_input = input("\nYou: ").strip()
        
        if user_input.lower() in ['exit', 'quit', 'bye']:
            print("Jarvis: Goodbye, sir.")
            break
            
        if not user_input:
            continue
            
        key, data = engine.find_match(user_input)
        
        if key:
            print(f"[Match Found: '{key}' (Confidence: fuzzy)]")
            response = engine.execute(key, data)
            print(f"Jarvis: {response}")
        else:
            print("Jarvis: I don't have a command for that yet, sir. I've logged the request.")

if __name__ == "__main__":
    main()
