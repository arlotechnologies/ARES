#include <jni.h>
#include <whisper.h>
#include <vector>
#include <string>
#include <mutex>
static std::mutex lock;
static whisper_context* ctx=nullptr;

extern "C" JNIEXPORT jbyteArray JNICALL Java_com_arlotechnologies_ares_Ear_decode(
    JNIEnv* env,jclass,jstring path,jshortArray pcm,jint length,jstring language){
    std::lock_guard<std::mutex> guard(lock);
    if (!ctx) {
        auto options=whisper_context_default_params();
        options.use_gpu=false;
        const char* file=env->GetStringUTFChars(path,nullptr);
        ctx=whisper_init_from_file_with_params(file,options);
        env->ReleaseStringUTFChars(path,file);
    }
    if (!ctx) return nullptr;
    std::vector<float> samples(length);
    auto data=env->GetShortArrayElements(pcm,nullptr);
    for(int i=0;i<length;++i) samples[i]=data[i]/32768.f;
    env->ReleaseShortArrayElements(pcm,data,JNI_ABORT);
    auto p=whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    p.n_threads=3;
    p.no_context=true;
    p.print_progress=p.print_realtime=p.print_timestamps=false;
    p.no_timestamps=true;
    p.language=env->GetStringUTFChars(language,nullptr);
    int rc=whisper_full(ctx,p,samples.data(),length);
    env->ReleaseStringUTFChars(language,p.language);
    if(rc) return nullptr;
    std::string result;
    for(int i=0;i<whisper_full_n_segments(ctx);i++)
        result+=whisper_full_get_segment_text(ctx,i);
    auto bytes=env->NewByteArray(result.size());
    env->SetByteArrayRegion(bytes,0,result.size(),reinterpret_cast<const jbyte*>(result.data()));
    return bytes;
}
