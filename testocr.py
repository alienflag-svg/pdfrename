import os
os.environ["PDF_OXIDE_MODEL_DIR"] = "D:\\projects\\pdfrename\\models\\"
from pdf_oxide import PdfDocument, OcrEngine, OcrConfig

#config = OcrConfig(use_v5=False)
# print(OcrConfig.__doc__)
# print(dir(OcrConfig()))

engine = OcrEngine(
    det_model_path="./models/PP-OCRv5_mobile_det_infer.onnx", 
    rec_model_path="./models/eslav_PP-OCRv5_mobile_rec_infer.onnx", 
    dict_path="./models/ppocrv5_eslav_dict.txt",    
    )



doc = PdfDocument("./doc01485520260928130044.pdf")
# page_text = doc.extract_text(0)
# print (page_text.strip())



ocr_parts = []
for i in range(doc.page_count()):
    try:
        if doc.has_text_layer(i):
            page_text = doc.extract_text(i)
        else:
            page_text = doc.extract_text_ocr(page=i, engine=engine)
        ocr_parts.append(page_text)
    except Exception:
        print('Error')
        ocr_parts.append("")
text = "\n".join(ocr_parts)
print(text) 


#text = doc.extract_text_ocr(page=0, engine=engine)
#print(repr(text))