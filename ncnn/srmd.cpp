// Stream BGR buffers through SRMD on one Vulkan device, no image files.
// Degradation parameters from nihui/srmd-ncnn-vulkan (MIT, license included).
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <algorithm>
#include <cstring>
#include <string>
#include <vector>
#include <unistd.h>
#include <net.h>
#include <command.h>

static constexpr float params[] = {
    -1.12360956e-08f,-1.36899159e-08f,1.85637958e-02f,2.86066886e-08f,
     3.35292965e-02f,8.37272935e-08f,-2.54424009e-07f,-3.16234976e-02f,
    -1.35169253e-02f,-1.10466090e-08f,3.84753793e-02f,3.79465739e-08f,
    -2.44916752e-01f,-8.02213490e-01f,-5.40549755e-01f,2.f/255
};

static int stream(const ncnn::VulkanDevice* dev, const int w, const int h, const int scale) {
    ncnn::Net net;
    net.set_vulkan_device(dev);
    net.opt.use_vulkan_compute = true;
    net.opt.use_fp16_arithmetic = false;
    net.opt.use_cooperative_matrix = false;
    net.opt.num_threads = 2;
    if (getenv("SRMD_FP32")) {
        net.opt.use_fp16_packed = net.opt.use_fp16_storage = net.opt.use_fp16_uniform = false;
    }
    // Avoid Winograd rounding artefacts on this DZN adapter.
    net.opt.use_winograd_convolution = net.opt.use_sgemm_convolution = false;
    const auto model = "srmd-ncnn-vulkan-20220728-ubuntu/models-srmd/srmd_x" + std::to_string(scale);
    if (net.load_param((model+".param").c_str()) || net.load_model((model+".bin").c_str())) return 5;
    if (!net.opt.use_vulkan_compute) return 6;
    auto opt = net.opt;
    opt.blob_vkallocator = opt.workspace_vkallocator = dev->acquire_blob_allocator();
    opt.staging_vkallocator = dev->acquire_staging_allocator();
    constexpr int pad = 12;
    const int W = w+pad*2, H = h+pad*2;
    ncnn::Mat x(W,H,19);
    for (int c=0;c<16;c++) x.channel(3+c).fill(params[c]);
    std::vector<unsigned char> raw(w*h*3), out(w*h*3*scale*scale);
    alarm(0);
    while (fread(raw.data(),1,raw.size(),stdin)==raw.size()) {
        alarm(120);
        for (int c=0;c<3;c++) {
            float* ch = x.channel(c);
            for (int y=0;y<H;y++) {
                const auto* row = raw.data()+std::clamp(y-pad,0,h-1)*w*3;
                for (int i=0;i<W;i++) ch[y*W+i]=row[std::clamp(i-pad,0,w-1)*3+2-c]*(1.f/255.f);
            }
        }
        ncnn::Mat result;
        ncnn::VkMat vx,vy;
        ncnn::VkCompute cmd(dev);
        auto ex=net.create_extractor();
        ex.set_blob_vkallocator(opt.blob_vkallocator);
        ex.set_workspace_vkallocator(opt.workspace_vkallocator);
        ex.set_staging_vkallocator(opt.staging_vkallocator);
        cmd.record_upload(x,vx,opt);
        if (ex.input("input",vx) || ex.extract("output",vy,cmd) || vy.empty()) return 7;
        cmd.record_download(vy,result,opt);
        if (cmd.submit_and_wait()) return 8;
        if (result.empty() || result.w!=W*scale || result.h!=H*scale || result.c!=3 || result.elemsize!=4) return 9;
        for (int c=0;c<3;c++) {
            const float* ch=result.channel(c);
            for (int y=0;y<h*scale;y++) {
                const auto* row=ch+(y+pad*scale)*result.w+pad*scale;
                unsigned char* dst=out.data()+y*w*scale*3;
                for (int i=0;i<w*scale;i++) {
                    if (!std::isfinite(row[i])) return 10;
                    dst[3*i+2-c]=std::clamp(row[i]*255.f+0.5f,0.f,255.f);
                }
            }
        }
        if (fwrite(out.data(),1,out.size(),stdout)!=out.size() || fflush(stdout)) break;
        alarm(0);
    }
    dev->reclaim_blob_allocator(opt.blob_vkallocator);
    dev->reclaim_staging_allocator(opt.staging_vkallocator);
    return 0;
}

int main(int argc,char** argv) {
    if (argc<4) return 1;
    int w=atoi(argv[1]),h=atoi(argv[2]),scale=atoi(argv[3]);
    if (w<4 || h<4 || w>1024 || h>1024 || scale<2 || scale>4) return 1;
    alarm(120);
    ncnn::create_gpu_instance();
    int id=-1;
    for (int i=0;i<ncnn::get_gpu_count();i++) {
        const auto& info = ncnn::get_gpu_info(i);
        fprintf(stderr,"NCNN %d vendor %04x type %d: %s\n",i,info.vendor_id(),info.type(),info.device_name());
        if ((info.type()!=3 && info.vendor_id()==0x1002 && strstr(info.device_name(),"6900 XT")) ||
            (argc==5 && !strcmp(argv[4],"--software-test") && info.type()==3)) {
            id=i;
            break;
        }
    }
    if (id<0) return 2;
    const auto* dev=ncnn::get_gpu_device(id);
    if (!dev) return 3;
    int status=stream(dev,w,h,scale);
    ncnn::destroy_gpu_instance();
    return status;
}
