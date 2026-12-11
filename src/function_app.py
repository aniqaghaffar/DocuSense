import azure.functions as func
import logging
import json
import re
import os
from datetime import datetime, timezone

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# ---------- HELPER: Document ko samajhna ----------

def classify_document(text):
    text_lower = text.lower()
    if "invoice" in text_lower or "amount" in text_lower or "total" in text_lower or "rs." in text_lower:
        return "Invoice"
    if "assignment" in text_lower or "deadline" in text_lower or "submit" in text_lower:
        return "Assignment"
    if "certificate" in text_lower or "certified" in text_lower:
        return "Certificate"
    if "medical" in text_lower or "report" in text_lower or "patient" in text_lower:
        return "Medical Report"
    if "cv" in text_lower or "resume" in text_lower or "experience" in text_lower:
        return "CV"
    return "General Document"

def extract_info(text):
    dates = re.findall(r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}-\d{2}-\d{2}", text)
    amounts = re.findall(r"(?:Rs\.?|PKR|USD|\$)\s?\d[\d,]*", text)
    emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
    return {
        "dates": list(set(dates))[:5],
        "amounts": list(set(amounts))[:5],
        "emails": list(set(emails))[:3]
    }

def make_summary(text, doc_type):
    clean = " ".join(text.split())[:1500]
    english = f"This is a {doc_type}. Key content: {clean[:600]}..."
    urdu = f"Ye ek {doc_type} hai. Is document me zaroori maloomat maujood hain. Barah-e-karam neeche Dates aur Amount check karein."
    return english, urdu

# ---------- 1. UPLOAD API - File lega, Blob me dalega ----------

@app.route(route="upload", methods=["POST"])
def upload_document(req: func.HttpRequest) -> func.HttpResponse:
    try:
        file = req.files.get("file")
        if not file:
            return func.HttpResponse(json.dumps({"error": "No file uploaded"}), status_code=400, mimetype="application/json")
        
        # Yahan file Blob me jayegi - abhi ke liye naam wapas bhejte hain
        # Agle step me Blob Storage connect karenge
        result = {
            "message": "File received",
            "filename": file.filename,
            "status": "Queued for processing",
            "uploaded_at": datetime.now(timezone.utc).isoformat()
        }
        return func.HttpResponse(json.dumps(result), status_code=200, mimetype="application/json")
    except Exception as e:
        logging.error(f"Upload error: {e}")
        return func.HttpResponse(json.dumps({"error": str(e)}), status_code=500, mimetype="application/json")

# ---------- 2. BLOB TRIGGER - Upload hote hi chalega ----------

@app.blob_trigger(arg_name="myblob", path="uploads/{name}", connection="AzureWebJobsStorage")
def blob_trigger_processor(myblob: func.InputStream):
    logging.info(f"Blob trigger fired! File: {myblob.name}, Size: {myblob.length} bytes")
    try:
        content = myblob.read()
        # PDF hai to text nikalenge - abhi simple decode
        try:
            text = content.decode("utf-8", errors="ignore")
        except:
            text = ""
        
        if len(text) < 50:
            text = f"Document {myblob.name} uploaded. Content extraction will run with PDF parser in next step."
        
        doc_type = classify_document(text)
        info = extract_info(text)
        eng_summary, urdu_summary = make_summary(text, doc_type)
        
        result = {
            "filename": myblob.name,
            "doc_type": doc_type,
            "summary_english": eng_summary,
            "summary_urdu": urdu_summary,
            "extracted": info,
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "status": "Processed"
        }
        logging.info(f"Processed: {json.dumps(result)}")
        # Agle step me ye result Cosmos DB / Table me save hoga
        
    except Exception as e:
        logging.error(f"Blob processing error: {e}")

# ---------- 3. DASHBOARD API - Saare results dega ----------

@app.route(route="documents", methods=["GET"])
def get_documents(req: func.HttpRequest) -> func.HttpResponse:
    # Agle step me ye Cosmos DB se aayega
    # Abhi demo data
    sample = [
        {
            "filename": "sample_invoice.pdf",
            "doc_type": "Invoice",
            "summary_english": "This is an Invoice...",
            "summary_urdu": "Ye ek Invoice hai...",
            "status": "Processed"
        }
    ]
    return func.HttpResponse(json.dumps(sample), status_code=200, mimetype="application/json")

# ---------- 4. HEALTH CHECK ----------

@app.route(route="health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps({"status": "DocuSense is running!"}), status_code=200, mimetype="application/json")