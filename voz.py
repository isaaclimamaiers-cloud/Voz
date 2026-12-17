import asyncio
import io
import re
import time
import traceback
import wave
import edge_tts
from flask import Flask, request, send_file
import miniaudio

app = Flask(__name__)

# Guarda áudios já falados na memória RAM para tocar instantaneamente (0.0s) se repetir
CACHE_AUDIO = {}

VOZES = {
    "pt-br-lunaneural": ("pt-BR-FranciscaNeural", "+40Hz", "+3%", 18500, "br_jp"),
    "es-es-lunaneural": ("es-ES-ElviraNeural", "+46Hz", "+24%", 18800, "normal"),
    "es-ep-lunaneural": ("es-ES-ElviraNeural", "+46Hz", "+24%", 18800, "normal"),
    "ja-jp-lunaneural": ("ja-JP-NanamiNeural", "+22Hz", "+15%", 17000, "jp"),
}

VOZ_CHINES = ("zh-CN-XiaoxiaoNeural", "+24Hz", "+15%", 17000)

def contem_chines(texto):
    tem_hanzi = bool(re.search(r"[\u4e00-\u9fff]", texto))
    tem_kana = bool(re.search(r"[\u3040-\u30ff]", texto))
    return tem_hanzi and not tem_kana

def limpar_texto(texto, modo):
    texto = re.sub(r"\([^)]*\)", "", texto)
    texto = texto.replace(".", " ")
    texto = re.sub(r"[^\w\s,!?~\u4e00-\u9fff\u3040-\u30ffÀ-ÿ-]", "", texto)
    texto = re.sub(r"\s+", " ", texto).strip()

    if modo == "jp":
        texto = re.sub(r"\b(não)\b", "naon", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\b(com)\b", "kon", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\b(bem)\b", "ben", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\b(sim)\b", "shin", texto, flags=re.IGNORECASE)
        texto = texto.replace("lh", "ri").replace("nh", "ni")
    elif modo == "br_jp":
        texto = re.sub(r"\b(aww+)\b", r"\1~!", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\b(oi)\b", "oiêê", texto, flags=re.IGNORECASE)
        if texto and texto[-1] not in ("!", "?"):
            texto += "!"
    else:
        if texto and texto[-1] not in ("!", "?"):
            texto += "!"

    return texto

async def gerar_bytes_mp3(texto, voz, pitch, rate):
    comunicacao = edge_tts.Communicate(texto, voz, pitch=pitch, rate=rate)
    audio_data = bytearray()
    async for chunk in comunicacao.stream():
        if chunk["type"] == "audio":
            audio_data.extend(chunk["data"])
    return bytes(audio_data)

def mp3_para_wav(mp3_bytes, formante_hz):
    decodificado = miniaudio.decode(
        mp3_bytes,
        output_format=miniaudio.SampleFormat.SIGNED16,
        nchannels=1,
        sample_rate=16000,
    )
    wav_buffer = io.BytesIO()
    with wave.open(wav_buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(formante_hz)
        wav_file.writeframes(decodificado.samples)
    return wav_buffer.getvalue()

@app.route("/v1/audio/speech", methods=["POST"])
def tts():
    inicio = time.time()
    try:
        data = request.get_json(force=True)
        texto_original = data.get("input", "").strip()
        if not texto_original:
            texto_original = "Oiêê!"

        if contem_chines(texto_original):
            voz, pitch, rate, formante_hz = VOZ_CHINES
            texto_final = limpar_texto(texto_original, "normal")
        else:
            escolha = str(data.get("voice", "pt-br-lunaneural")).lower().strip()
            voz, pitch, rate, formante_hz, modo = VOZES.get(
                escolha, VOZES["pt-br-lunaneural"]
            )
            texto_final = limpar_texto(texto_original, modo)

        if not texto_final:
            texto_final = "Awn!"

        chave_cache = (texto_final, voz, pitch, rate, formante_hz)
        if chave_cache in CACHE_AUDIO:
            wav_bytes = CACHE_AUDIO[chave_cache]
            print(f"[CACHE 0.00s] {texto_final}")
        else:
            mp3_bytes = asyncio.run(gerar_bytes_mp3(texto_final, voz, pitch, rate))
            wav_bytes = mp3_para_wav(mp3_bytes, formante_hz)
            CACHE_AUDIO[chave_cache] = wav_bytes
            print(f"[GERADO em {time.time() - inicio:.2f}s] {texto_final}")

        return send_file(
            io.BytesIO(wav_bytes), mimetype="audio/wav", download_name="fala.wav"
        )

    except Exception as e:
        print("=== ERRO NO SERVIDOR DE VOZ ===")
        traceback.print_exc()
        return {"error": str(e)}, 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050, threaded=True)
