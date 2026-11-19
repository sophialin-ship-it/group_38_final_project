import { PitchDetector } from "https://esm.sh/pitchy@4.1.0";

const synth = new Tone.Synth().toDestination();
let recordedNotes = []; 
let currentMode = null; // 'keyboard' 或 'mic'

// 畫面區塊 DOM
const viewHome = document.getElementById("view-home");
const viewWorkspace = document.getElementById("view-workspace");
const sectionKeyboard = document.getElementById("section-keyboard");
const sectionMic = document.getElementById("section-mic");
const switchModeBtn = document.getElementById("switch-mode-btn");
const chipsContainer = document.getElementById("note-chips");
const micBtn = document.getElementById("mic-btn");
const micStatus = document.getElementById("mic-status");

// --- 1. 畫面與模式切換邏輯 ---
function enterMode(mode) {
  currentMode = mode;
  viewHome.classList.add("hidden");
  viewWorkspace.classList.remove("hidden");

  if (mode === "keyboard") {
    stopMicIfRecording(); // 若原本在錄音，切換時自動關閉麥克風
    sectionKeyboard.classList.remove("hidden");
    sectionMic.classList.add("hidden");
    switchModeBtn.textContent = "🎤 切換至麥克風哼唱";
  } else if (mode === "mic") {
    sectionKeyboard.classList.add("hidden");
    sectionMic.classList.remove("hidden");
    switchModeBtn.textContent = "🎹 切換至鍵盤輸入";
  }
}

document.getElementById("choose-keyboard").onclick = () => enterMode("keyboard");
document.getElementById("choose-mic").onclick = () => enterMode("mic");

document.getElementById("back-btn").onclick = () => {
  stopMicIfRecording();
  currentMode = null;
  viewWorkspace.classList.add("hidden");
  viewHome.classList.remove("hidden");
};

switchModeBtn.onclick = () => {
  enterMode(currentMode === "keyboard" ? "mic" : "keyboard");
};

// --- 2. 音符新增與標籤渲染 ---
function addNote(note, midi) {
  recordedNotes.push({ note, midi: Number(midi) });
  renderChips();
  if (Tone.context.state !== "running") Tone.start();
  synth.triggerAttackRelease(note, "8n");
}

function renderChips() {
  chipsContainer.innerHTML = "";
  recordedNotes.forEach((item, index) => {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = `${item.note} ×`;
    chip.onclick = () => {
      recordedNotes.splice(index, 1);
      renderChips();
    };
    chipsContainer.appendChild(chip);
  });
}

// --- 3. 虛擬鋼琴與電腦鍵盤（僅在 keyboard 模式有效） ---
document.querySelectorAll(".key").forEach((btn) => {
  btn.addEventListener("click", () => {
    addNote(btn.dataset.note, btn.dataset.midi);
  });
});

const KEY_MAP = {
  a: { note: "C4", midi: 60 }, w: { note: "C#4", midi: 61 },
  s: { note: "D4", midi: 62 }, e: { note: "D#4", midi: 63 },
  d: { note: "E4", midi: 64 }, f: { note: "F4", midi: 65 },
  t: { note: "F#4", midi: 66 }, g: { note: "G4", midi: 67 },
  y: { note: "G#4", midi: 68 }, h: { note: "A4", midi: 69 },
  u: { note: "A#4", midi: 70 }, j: { note: "B4", midi: 71 },
  k: { note: "C5", midi: 72 }
};

window.addEventListener("keydown", (e) => {
  if (currentMode !== "keyboard" || e.repeat) return; // 非鍵盤模式不觸發
  const mapped = KEY_MAP[e.key.toLowerCase()];
  if (mapped) {
    addNote(mapped.note, mapped.midi);
  } else if (e.key === "Backspace" && recordedNotes.length > 0) {
    recordedNotes.pop();
    renderChips();
  }
});

// --- 4. 麥克風錄音與音高偵測 ---
let isRecording = false;
let micStream = null;
let audioContext = null;

function stopMicIfRecording() {
  if (!isRecording) return;
  micStream.getTracks().forEach((track) => track.stop());
  audioContext.close();
  isRecording = false;
  micBtn.textContent = "🎤 開始錄音哼唱";
  micBtn.classList.remove("recording");
  micStatus.textContent = "錄音已停止，您可以點擊下方標籤刪除錯音，或切換至鍵盤微調。";
}

micBtn.addEventListener("click", async () => {
  if (isRecording) {
    stopMicIfRecording();
    return;
  }

  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    audioContext = new AudioContext();
    const source = audioContext.createMediaStreamSource(micStream);
    const analyser = audioContext.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(analyser);

    const detector = PitchDetector.forFloat32Array(analyser.fftSize);
    const inputBuffer = new Float32Array(detector.inputLength);

    isRecording = true;
    micBtn.textContent = "⏹️ 停止錄音";
    micBtn.classList.add("recording");
    micStatus.textContent = "正在聆聽您的哼唱...";

    let lastMidi = null;
    let stableFrames = 0;

    function detectLoop() {
      if (!isRecording) return;
      analyser.getFloatTimeDomainData(inputBuffer);
      const [pitch, clarity] = detector.findPitch(inputBuffer, audioContext.sampleRate);

      if (clarity > 0.9 && pitch > 80 && pitch < 1000) {
        const currentMidi = Math.round(69 + 12 * Math.log2(pitch / 440));
        if (currentMidi === lastMidi) {
          stableFrames++;
          if (stableFrames === 12) {
            addNote(midiToNoteName(currentMidi), currentMidi);
          }
        } else {
          lastMidi = currentMidi;
          stableFrames = 1;
        }
      } else {
        lastMidi = null;
        stableFrames = 0;
      }
      requestAnimationFrame(detectLoop);
    }
    detectLoop();
  } catch (err) {
    alert("無法開啟麥克風，請確認瀏覽器權限。");
    console.error(err);
  }
});

function midiToNoteName(midi) {
  const names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  return names[midi % 12] + (Math.floor(midi / 12) - 1);
}

// --- 5. 清空與送出 ---
document.getElementById("clear-btn").onclick = () => {
  recordedNotes = [];
  renderChips();
};

document.getElementById("search-btn").onclick = () => {
  const midiArray = recordedNotes.map((n) => n.midi);
  alert("準備送給後端的 MIDI 陣列：\n" + JSON.stringify(midiArray));
};