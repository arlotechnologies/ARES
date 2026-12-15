import react from '@vitejs/plugin-react'
export default {
  plugins:[react()], publicDir:false,
  build:{target:'es2020', outDir:'../../dist/android/assets', emptyOutDir:true,
    rollupOptions:{input:'android.html'}}
}

