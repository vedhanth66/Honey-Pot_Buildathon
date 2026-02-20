import ollama

from pydantic import BaseModel, ValidationError
import time

OLLAMA_MODEL = "gemma3:12b-it-qat"

class PhoneNumber(BaseModel):
    country_code_with_plus: str|None
    ten_digit_num: int

class JournalResponse(BaseModel):
    bank_account_numbers: list[int]|None
    upi_ids: list[str]|None
    links: list[str]|None
    suspicious_keywords: list[str]|None
    email_ids: list[str]|None
    monetory_amounts: list[float]|None
    phone_numbers: list[PhoneNumber]|None
    conversation_summary: str

sys_prompt = """You are a journalist. You are provided a conversation summary snippet of a Scammer trying to scam a user. Your Job is to summarize the SCAMMER's exact intent into 1 to 5 lines. Also provide all the details the scammer has provided (phone, UPI, links, bank accounts, email addresses, monetory amounts). If the information isn't available, set it to null. For summary: DO NOT overflow, STAY WITHIN 5 LINES. Content: 
Hello There, You KYC for account number XXXXX123 needs to be updated by this weekend. My Phone number is 93-985174745
-----
Yes, Here's my email ID fakeuser.kiil@gg.com. You NEED to pay me 1K Rs within tomorrow to confirm slot availability.
-----
Yes, there is a lucky draw of 12 Lakhs attached.
-----
No sorry, I cannot give you my UPI ID. You need to do a direct bank transfer immediately.
-----
Bank account is 856745890, Axis bank.
-----
Send me the OTP you have recieved now."""

model_response = ""
llm_extracted_data: JournalResponse|None = None
start = time.time()
try:
    resp = ollama.generate(model=OLLAMA_MODEL, prompt=sys_prompt, options={"temperature": 0.8, "num_predict": 1024}, format=JournalResponse.model_json_schema())
    model_response = resp.response
    llm_extracted_data = JournalResponse.model_validate_json(model_response)
except ValidationError as e:
    print(f"FINAL OUTPUT: LLM Model output couldn't be converted to JSON: \n\"\"\"{model_response}\"\"\"\nError: {e}")

print(f"Time: {time.time() - start}s")
print(llm_extracted_data)