"""MuPDF must not be used from two threads at once; everything takes turns here."""
import threading

PDF_LOCK = threading.RLock()
