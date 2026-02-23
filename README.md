📖 The Story
A friend who owns an A/C & Refrigerator repair shop was spending 200–300 AED every month just to have someone manually type out his handwritten bills into Excel.
I built this to fix that.
Upload photos of your bills → click one button → download a clean Excel file. That's it.

✨ Features

📸 Upload bill photos — supports JPG, JPEG, PNG
🤖 3-Model AI Pipeline — automatically switches between models based on availability and limits
📊 Auto VAT Calculation — calculates 5% VAT and total cost automatically
🎨 Formatted Excel Output — borders, blue headers, auto-fitted columns, color-coded errors


🤖 AI Pipeline
The app uses three free AI models in sequence:
🔵 Phase 1 Gemini 2.5 Flash Google AI Studio First 40 bills 20 requests/day
🟠 Phase 2 NVIDIA Nemotron Nano 12B VL OpenRouter Bills 41+50 requests/day
🔴 Fall back Llama 4 Scout 17B Groq Failed bills only 1000 requests/day
If a bill fails or returns incomplete data from any model, it is automatically sent to the next one. If all 3 fail, the bill is marked as ERROR in the output.
Total monthly cost: $0

📊 Excel Output Columns
Column 
Description
S.NO.
Bill number from the handwritten bill
DateDate in DD.MM.YYYY format
Emirate Area/location (e.g. Rigga, Ajman, RAK)
Flat Number Flat or shop number as written
DESCRIPTION3-4 word summary of the repair work
QTY Number of items repaired
UNIT PRICE Subtotal from the billTOTAL IN AED Subtotal amount 
5% VAT Auto-calculated (5% of subtotal)
TOTAL IN COSTFinal total (subtotal + VAT)

🚀 Getting Started
1. Clone the repository
   
bashgit clone https://github.com/Ali-irtza/AL-HALAL-Bill-Analyzer.git
cd AL-HALAL-Bill-Analyzer

2. Install dependencies
   
bashpip install -r requirements.txt

4. Add your API keys

Create a file at .streamlit/secrets.toml:
tomlGEMINI_API_KEY = "your-gemini-key"
OPENROUTER_API_KEY = "your-openrouter-key"
GROQ_API_KEY = "your-groq-key"
Or paste them directly in the except block at the top of final_model.py for local testing.

5. Run the app
bashstreamlit run final_model.py

🔑 Getting Free API Keys
Provider Link Free LimitGoogle Geminiaistudio.google.com20 requests/dayOpenRouteropenrouter.ai50 requests/dayGroqconsole.groq.com1000 requests/day

🌐 Deployment
This app is deployed on Streamlit Community Cloud for free.

Push final_model.py and requirements.txt to GitHub
Go to share.streamlit.io
Connect your GitHub repo and deploy
Add your API keys in Settings → Secrets

The app stays live forever as long as it receives at least one visit every 7 days.

📦 Requirements
streamlit
google-genai
openai
pillow
pandas
openpyxl

🛠️ Tech Stack

Python 3.11
Streamlit — web interface
Google GenAI SDK — Gemini API
OpenAI SDK — used for both OpenRouter and Groq (OpenAI-compatible)
Pandas — data processing
OpenPyXL — Excel generation with formatting
Pillow — image handling


👨‍💻 Built By
M-Ali Irtza

📄 License
MIT License — free to use, modify and distribute.
