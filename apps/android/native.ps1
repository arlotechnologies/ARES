$sdk = "$env:LOCALAPPDATA/Android/Sdk"
$bin = "$sdk/cmake/3.22.1/bin"
foreach ($abi in 'arm64-v8a','x86_64') {
    $dir = "dist/native/$abi"
    & "$bin/cmake.exe" -S apps/android -B $dir -G Ninja "-DCMAKE_MAKE_PROGRAM=$bin/ninja.exe" "-DCMAKE_TOOLCHAIN_FILE=$sdk/ndk/28.2.13676358/build/cmake/android.toolchain.cmake" "-DANDROID_ABI=$abi" -DBUILD_SHARED_LIBS=OFF -DANDROID_PLATFORM=android-26 -DCMAKE_BUILD_TYPE=Release -DANDROID_STL=c++_static -DGGML_OPENMP=OFF -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=OFF
    if ($LASTEXITCODE) { exit 1 }
    & "$bin/cmake.exe" --build $dir --target offline -j 4
    if ($LASTEXITCODE) { exit 1 }
}
