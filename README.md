# Tìm kiếm nâng cao Castle5000

Đồ án DS314.R11 của nhóm Pandora, Khoa Khoa học và Kỹ thuật Thông tin. Thành viên Nguyễn Minh Thắng.

Ứng dụng chạy cạnh Oxford WISE tại commit `fcfa443fbb46eb361bb19151339338616838a5b5`. WISE lập hai chỉ mục SigLIP2 và OWLv2, trả ảnh và bounding box qua API gốc. Ứng dụng gọi API `/search2` và đọc bảng `media` ở chế độ chỉ đọc để ánh xạ `media_id` sang tên ảnh Castle5000.

Bộ tách câu tiếng Việt hỗ trợ nhóm giờ, các mẫu trước/sau và quan hệ 2D. Có thể xem cách tách câu, sửa bằng biểu mẫu, rồi tìm lại. Khi lập chỉ mục, OWLv2 lưu vector và bounding box của các vùng có vật thể tiềm năng. Khi tìm, ứng dụng gửi riêng hai tên vật thể do người dùng nhập và tính quan hệ trên các cặp bounding box cùng ảnh. Với truy vấn trước/sau, ảnh chứng cứ phải cùng nhóm giờ và nằm đúng phía của ảnh đích theo số khung. Nội dung của hai ảnh vẫn dựa trên độ khớp của SigLIP2.

## Chạy bằng Docker Desktop

Bộ ảnh Castle5000 và bảng câu hỏi KIS do môn Truy xuất thông tin cung cấp qua [Courses UIT](https://courses.uit.edu.vn/). Tải gói được cấp cho lớp, giải nén và đặt biến `CASTLE_IMAGES` đến thư mục chứa 5.000 ảnh JPEG. Nếu đã có cây dữ liệu của dự án thi, đường dẫn mặc định là `../castle5000_contest/data/images`. Đặt ảnh trực tiếp trong thư mục này, giữ nguyên tên kiểu `12_635.jpg`.

Thư mục `wise/` phải là bản nguồn của Oxford tại commit đã chốt. Nếu thư mục đó chưa có, tạo bằng hai lệnh sau.

```powershell
git clone https://github.com/ox-vgg/wise.git wise
git -C wise switch --detach fcfa443fbb46eb361bb19151339338616838a5b5
```

Lần dựng đầu và bộ nhớ đệm của hai checkpoint cần khoảng 40 GB trên ổ chứa dữ liệu Docker trong môi trường đã thử. GPU NVIDIA cần được Docker nhận diện. Nếu ảnh JPEG nằm ngoài thư mục dữ liệu mặc định, đặt biến `CASTLE_IMAGES` đến thư mục ảnh. Các lệnh dưới đây dùng cú pháp PowerShell.

```powershell
docker compose build
$project = '/projects/castle5000'
$siglip = 'mlfoundations/open_clip/ViT-B-16-SigLIP2-512/webli'
$owl = 'transformers/owlv2/google/owlv2-base-patch16-ensemble'
$config = '{"default":{"compile":false},"transformers/owlv2/google/owlv2-base-patch16-ensemble":{"objectness_threshold":0.1,"model_kwargs":{"dtype":"float16"}}}'

docker compose run --rm wise extract-features /castle/images --project-dir $project --image-feature-id $siglip
docker compose run --rm wise create-index --project-dir $project --feature-id $siglip
docker compose run --rm -e TORCH_ALLOW_TF32_CUBLAS_OVERRIDE=1 -e "FEATURE_EXTRACTOR_CONFIG=$config" wise extract-features --project-dir $project --image-feature-id $owl --no-thumbnails --yes
docker compose run --rm wise create-index --project-dir $project --feature-id $owl
docker compose up -d
```

- [Tìm kiếm nâng cao](http://127.0.0.1:9672/)
- [WISE gốc](http://127.0.0.1:9670/castle5000/)
- [API của ứng dụng](http://127.0.0.1:9672/docs)

Thư mục project mặc định là `runtime/projects`. Có thể đặt `CASTLE_PROJECTS` trong `.env` để dùng một thư mục khác. Checkpoint của hai model nằm trong volume Docker `castle5000-advanced_models`. Nếu cần tải checkpoint lần đầu, đặt `HF_HUB_OFFLINE=0`. Cấu hình trích xuất OWLv2 sử dụng FP16 và ngưỡng objectness 0,10 để giảm thời gian chạy và kích thước chỉ mục vùng trên GPU 6 GB. Có thể chạy WISE với riêng SigLIP2 sau hai lệnh lập chỉ mục đầu tiên. Sau khi thêm OWLv2 hoặc thay project WISE, chạy lại `docker compose up -d` rồi khởi động lại hai dịch vụ nếu chỉ mục được cập nhật tại chỗ.

## Kiểm thử đối chứng

Để tạo lại bộ đánh giá, cài `openpyxl` cùng các thư viện ứng dụng rồi trích sheet KIS từ workbook do môn học cung cấp.

```powershell
python -m pip install -r requirements.txt openpyxl
python prepare_kis.py "duong-dan-toi-workbook.xlsx" "duong-dan-toi-anh" cases.json
python evaluate.py cases.json --k 24
```

Chạy `python -m unittest discover -s tests -v` sau khi cài `requirements.txt` để kiểm tra hợp đồng HTTP, bộ phân tích và bước ghép bằng chứng. Bộ test dùng phản hồi WISE giả lập nên có thể kiểm tra độc lập với GPU.

Khi đo trên ảnh thật, dùng cùng danh sách câu hỏi và `media_id` cho WISE gốc và ứng dụng nâng cao. Ghi riêng ảnh đích, ảnh chứng cứ thời gian và cặp vùng vật thể đã gán nhãn. Khi chỉ định nhóm giờ, ứng dụng lọc thứ hạng SigLIP2 của cả tập ảnh trước khi cắt danh sách ứng viên. Luồng không gian kiểm tra tối đa 4.000 vùng ứng viên trên mỗi tên vật thể. Phản hồi API ghi số ứng viên đã nhận từ WISE để có thể đối chiếu lỗi bỏ sót ở bước truy xuất và lỗi ở bước kiểm tra điều kiện.

`python evaluate.py cases.json --k 24` đo Hit@K, Precision@K, Recall@K, MAP@K, MRR@K và nDCG@K trên hai hệ thống. AP@K chia cho số nhỏ hơn giữa K và tổng ảnh đúng của câu; nDCG dùng nhãn nhị phân. Khi đặt `CASTLE_PROJECTS` khác mặc định, truyền `--db` với đường dẫn đến `castle5000/metadata/internal.db` của project đang phục vụ. File đầu vào là mảng JSON. Mỗi mục có `id`, `baseline_text`, `advanced` theo schema request tại `/docs`, và `targets` chứa danh sách tên JPEG đúng. Có thể thêm `temporal_evidence` ánh xạ tên ảnh đích đến danh sách ảnh manh mối đúng, hoặc `spatial_evidence` ánh xạ tên ảnh đích đến danh sách cặp `subject` và `object`. Mỗi box dùng `[x, y, w, h]` chuẩn hóa. Để được tính là có chứng cứ không gian, cả hai box phải đạt IoU từ 0,5 với cặp được gán nhãn.

## Ví dụ demo

Nhập “Tìm ảnh ghế nằm bên trái đèn sau khi có người đứng gần ghế lúc 12h” rồi chọn **Xem cách hiểu**. Bấm **Tìm ảnh** để chạy truy vấn. Một lần chạy trên bộ Castle5000 trả ảnh đích `12_635.jpg` với hai khung đề xuất và ảnh manh mối `12_595.jpg`. Chênh lệch là 40 theo chỉ số khung.

