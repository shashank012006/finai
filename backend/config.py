import os
from datetime import timedelta
from dotenv import load_dotenv

env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
if os.path.exists(env_path):
    load_dotenv(env_path)

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'finai_super_secret_jwt_key_2026_production_secure_key_64_bytes')
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY', 'finai_jwt_secret_token_key_9988_super_secure_64bytes_key')
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(days=7)
    
    # PostgreSQL connection URL
    # Format: postgresql://username:password@localhost:5432/database_name
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL', 
        'postgresql+psycopg2://shashankv@localhost:5432/finai_db'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # File Upload settings
    UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max upload limit
    
    # LLM & AI Provider settings
    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY') or os.environ.get('LLM_API_KEY', '')
    GEMINI_MODEL = os.environ.get('GEMINI_MODEL') or os.environ.get('LLM_MODEL', 'gemini-1.5-flash')
    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY', '')
    OPENAI_MODEL = os.environ.get('OPENAI_MODEL', 'gpt-4o-mini')
    LLM_API_KEY = GEMINI_API_KEY
    LLM_PROVIDER = os.environ.get('LLM_PROVIDER', 'gemini')
    LLM_MODEL = GEMINI_MODEL
    
    # Model storage path
    MODEL_DIR = os.environ.get(
        'MODEL_DIR',
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models')
    )
