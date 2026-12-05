class CocoInput extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frames = new Float32Array(1024)
    this.index = 0
  }
  process(inputs) {
    const input = inputs[0][0]
    if (input) for (const sample of input) {
      this.frames[this.index++] = sample
      if (this.index === this.frames.length) {
        this.port.postMessage(this.frames)
        this.index = 0
      }
    }
    return true
  }
}
registerProcessor('coco-input', CocoInput)

