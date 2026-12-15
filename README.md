# Tradutor_ComLegenda

Legendas ao vivo do **áudio que o computador está tocando** (YouTube, vídeos, reuniões): captura loopback, transcreve com faster-whisper, traduz para português do Brasil e mostra numa janela sobreposta. Salva `.srt` e `.txt`.

## Instalação (Windows)

1. Instale o Python 3.12 e, para GPU, o driver NVIDIA atualizado.
2. Rode `setup.bat` (cria `.venv` e instala tudo, incluindo cuBLAS/cuDNN via pip).
3. Rode `.venv\Scripts\python main.py`.

Linux: `sudo apt install libportaudio2 python3-tk`, depois `pip install -r requirements.txt` e `python main.py`. O áudio vem de um dispositivo "monitor" do PulseAudio/PipeWire.

## Uso

```
python main.py                      # usa config.yaml
python main.py --list-devices       # lista dispositivos
python main.py --audio-device "Fones"  --model base
python main.py --no-overlay         # só console
```

Janela: arraste com o botão esquerdo; botão direito ou Esc fecha. O texto parcial aparece em amarelo e vira branco quando a frase é finalizada. Transcrições ficam em `transcricoes/`.

## Estrutura

- `main.py`: orquestra as threads e mostra a latência de cada etapa.
- `audio_capture.py`: loopback WASAPI/monitor, quadros de 30 ms, 16 kHz mono; descarta áudio antigo.
- `asr.py`: faster-whisper (CUDA float16, senão CPU int8), warm-up, parciais e finais.
- `translator.py`: Argos (offline), DeepL/Google (`DEEPL_API_KEY`/`GOOGLE_API_KEY`), cache.
- `overlay.py`: janela Tkinter com contorno preto.
- `config.py` e `config.yaml`: configurações.

Fluxo: captura → fila de áudio → ASR (VAD) → fila → tradução → fila → janela.

## GPU

Com `device: auto` o programa tenta CUDA e faz um warm-up; se falhar, usa CPU e registra o motivo em `legenda.log`. A compatibilidade das DLLs depende do driver e da versão do ctranslate2, e não foi testada em todos os sistemas.

## Velocidade x precisão

- Mais rápido: `model: tiny` ou `base`, `beam_size: 1`, `step_s` maior (1.0), `max_utterance_s` menor.
- Mais preciso: `small` ou `distil-large-v3` (inglês) na GPU, `beam_size: 3-5`, `endpoint_silence_s` maior.
- Atraso alto: veja "fila" e "ASR" no console. Se o ASR passar de ~500 ms, troque para um modelo menor.
- Falta de legenda: reduza `energy_threshold`. Ruído demais: aumente.
- `translator: whisper` só traduz para inglês. Para pt-BR use `argos`, `deepl` ou `google`.

## Primeira execução

O modelo (Hugging Face) e os pacotes Argos são baixados uma vez. Se a conexão travar, baixe o modelo e use `model: C:\\caminho\\pasta`.
