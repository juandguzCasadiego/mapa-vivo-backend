import { promisify } from 'node:util'
import { inflate } from 'node:zlib'
import { addDecoder, BaseDecoder } from 'geotiff'

const inflateAsync = promisify(inflate)

/** Descomprime con zlib nativo, fuera del hilo que atiende las peticiones. */
class NativeDeflate extends BaseDecoder {
  override async decodeBlock(buffer: ArrayBufferLike): Promise<ArrayBufferLike> {
    const data = await inflateAsync(new Uint8Array(buffer))
    return data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength)
  }
}

// 8 y 32946 son los códigos de Deflate en TIFF.
export function useNativeInflate(): void {
  addDecoder([8, 32946], async () => NativeDeflate)
}
