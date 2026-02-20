import re

import logging
logger = logging.getLogger()

class LanguageHandler:
    def __init__(self):
        self.translator = None
        self._init_translator()
    
    def _init_translator(self):
        try:
            from deep_translator import GoogleTranslator
            self.translator = GoogleTranslator
            self.translator_type = 'deep_translator'
            logger.info("Language handler initialized: deep_translator")
        except ImportError:
            self.translator_type = None
            logger.warning("No translation library available")
    
    def detect_language(self, text: str) -> tuple[str, str]:
        if not text or len(text.strip()) < 3:
            return 'en', 'English'
        
        try:
            text_for_detection = self._strip_urls(text)
            
            if not text_for_detection or len(text_for_detection.strip()) < 3:
                return 'en', 'English'
            
            if self._contains_devanagari(text_for_detection):
                return 'hi', 'Hindi'
            elif self._contains_tamil(text_for_detection):
                return 'ta', 'Tamil'
            elif self._contains_telugu(text_for_detection):
                return 'te', 'Telugu'
            elif self._contains_kannada(text_for_detection):
                return 'kn', 'Kannada'
            else:
                if any(ord(c) > 127 for c in text_for_detection):
                    return 'unknown', 'Unknown'
                return 'en', 'English'
            
        except Exception as e:
            logger.error(f"Language detection error: {e}")
            return 'en', 'English'
    
    def translate_to_language(self, text: str, target_lang: str) -> str:
        if target_lang == 'en' or target_lang == 'unknown' or not self.translator_type:
            return text
        
        try:
            from deep_translator import GoogleTranslator
            translator = GoogleTranslator(source='en', target=target_lang)
            translated = translator.translate(text[:500])
            logger.info(f"Translated to {target_lang}: {text[:30]}... -> {translated[:30]}...")
            return translated
        except Exception as e:
            logger.error(f"Translation to {target_lang} failed: {e}")
            return text
    
    def translate_for_detection(self, text: str, source_lang: str) -> str:
        if source_lang == 'en' or source_lang == 'unknown':
            return text
        
        try:
            text_for_detection = self._strip_urls(text)
            
            if not text_for_detection:
                return text
            
            from deep_translator import GoogleTranslator
            translator = GoogleTranslator(source=source_lang, target='en')
            translated = translator.translate(text_for_detection[:500])
            
            urls = self._extract_urls(text)
            if urls:
                translated = translated + " " + " ".join(urls)
            
            logger.info(f"Translated from {source_lang}: {text_for_detection[:50]}... -> {translated[:50]}...")
            return translated
            
        except Exception as e:
            logger.error(f"Translation from {source_lang} failed: {e}")
            return text
    
    @staticmethod
    def _strip_urls(text: str) -> str:
        try:
            text = re.sub(r'(?:http[s]?:\/\/.)?(?:www\.)?[-a-zA-Z0-9@%._\+~#=]{2,256}\.[a-z]{2,6}\b(?:[-a-zA-Z0-9@:%_\+.~#?&\/\/=]*)', '', text)
            return text.strip()
        except:
            return text
    
    @staticmethod
    def _extract_urls(text: str) -> list[str]:
        try:
            return re.findall(r'(?:http[s]?:\/\/.)?(?:www\.)?[-a-zA-Z0-9@%._\+~#=]{2,256}\.[a-z]{2,6}\b(?:[-a-zA-Z0-9@:%_\+.~#?&\/\/=]*)', text)
        except:
            return []
    
    @staticmethod
    def _contains_devanagari(text: str) -> bool:
        try:
            return bool(re.search(r'[\u0900-\u097F]', text))
        except:
            return False
    
    @staticmethod
    def _contains_tamil(text: str) -> bool:
        try:
            return bool(re.search(r'[\u0B80-\u0BFF]', text))
        except:
            return False
    
    @staticmethod
    def _contains_telugu(text: str) -> bool:
        try:
            return bool(re.search(r'[\u0C00-\u0C7F]', text))
        except:
            return False
    
    @staticmethod
    def _contains_kannada(text: str) -> bool:
        try:
            return bool(re.search(r'[\u0C80-\u0CFF]', text))
        except:
            return False
