# Truy xuất ảnh Castle5000 trên nền Oxford WISE

Đồ án Truy xuất thông tin, lớp DS314.R11, Khoa Khoa học và Kỹ thuật Thông tin.

Nguyễn Minh Thắng, nhóm Pandora. Giảng viên hướng dẫn là TS. Trần Quang Linh.

Trong 5.000 ảnh chụp cùng căn bếp, nhiều ảnh có cả ghế và đèn. Để tìm một ảnh cụ thể, người xem có thể nhớ vị trí chiếc ghế hoặc một hành động xảy ra trước đó. Ứng dụng cho phép dùng những chi tiết này làm điều kiện tìm ảnh.

[Oxford WISE](https://github.com/ox-vgg/wise) tạo chỉ mục SigLIP2 cho toàn ảnh và OWLv2 cho từng vùng. Ứng dụng gọi `/search2` của WISE, đọc tên ảnh từ SQLite ở chế độ chỉ đọc và ghép các kết quả. Mã WISE giữ nguyên ở commit `fcfa443fbb46eb361bb19151339338616838a5b5`.

## Cấu trúc mã nguồn

| Tệp | Công việc |
| --- | --- |
| [static/](castle_search/static/) và [web.py](castle_search/web.py) | Nhập câu, xem điều kiện, tìm ảnh và mở ảnh gốc. |
| [planning.py](castle_search/planning.py) | Tách nhóm giờ, mô tả manh mối và quan hệ theo mẫu câu. |
| [wise_client.py](castle_search/wise_client.py) | Gọi WISE để tìm ảnh hoặc vùng theo tên vật thể. |
| [retrieval.py](castle_search/retrieval.py) | Lọc theo nhóm giờ, ghép theo mã ảnh và xếp hạng. |
| [matching.py](castle_search/matching.py) | So thứ tự khung, tâm vùng và độ chồng lấn. |
| [dres.py](castle_search/dres.py) | Kiểm tra câu đang thi và gửi ảnh KIS hoặc văn bản QA khi người dùng xác nhận. |
| [prepare_kis.py](prepare_kis.py) và [evaluate.py](evaluate.py) | Trích câu hỏi và tính sáu chỉ số truy xuất. |
| [contest_scores.py](contest_scores.py) | Tính lại bảng điểm thi từ CSV của lớp. |

## Chuẩn bị dữ liệu và tạo chỉ mục

Môi trường đã thử gồm Docker Desktop với GPU NVIDIA, Git, PowerShell 7 và Python 3.12 hoặc 3.13 để chạy các lệnh đánh giá.

Bộ ảnh Castle5000 và bảng câu hỏi KIS do môn Truy xuất thông tin cung cấp qua [Courses UIT](https://courses.uit.edu.vn/). Tải gói được cấp cho lớp, giải nén và đặt biến `CASTLE_IMAGES` đến thư mục chứa 5.000 ảnh JPEG. Nếu đã có cây dữ liệu của dự án thi, đường dẫn mặc định là `../castle5000_contest/data/images`. Đặt ảnh trực tiếp trong thư mục này, giữ nguyên tên kiểu `12_635.jpg`.

Thư mục `wise/` phải là bản nguồn của Oxford tại commit đã chốt. Nếu thư mục đó chưa có, tạo bằng hai lệnh sau.

```powershell
git clone https://github.com/ox-vgg/wise.git wise
git -C wise switch --detach fcfa443fbb46eb361bb19151339338616838a5b5
```

Lần dựng đầu và bộ nhớ đệm của hai checkpoint cần khoảng 40 GB trên ổ chứa dữ liệu Docker trong môi trường đã thử. GPU NVIDIA cần được Docker nhận diện. Thay đường dẫn ở dòng đầu bằng thư mục ảnh trên máy và chạy trong cùng một cửa sổ PowerShell. Các lệnh dưới đây dùng cú pháp PowerShell.

```powershell
$env:CASTLE_IMAGES = (Resolve-Path "../castle5000_contest/data/images").Path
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

Thư mục project mặc định là `runtime/projects`. Biến `CASTLE_PROJECTS` trong `.env` cho phép dùng một thư mục khác. Checkpoint của hai mô hình nằm trong volume Docker `castle5000-advanced_models`. Lần tải checkpoint đầu tiên dùng `HF_HUB_OFFLINE=0`. Nhóm trích vùng OWLv2 ở FP16 với ngưỡng objectness 0,10 trên GPU 6 GB. Sau khi cập nhật chỉ mục tại chỗ, chạy `docker compose restart wise advanced` để hai dịch vụ nạp lại dữ liệu.

## Thử một câu truy vấn

Trên giao diện cổng 9672, nhập “Tìm ảnh ghế nằm bên trái đèn sau khi có người đứng gần ghế lúc 12h”. Chọn **Xem cách hiểu** để kiểm tra nhóm giờ 12, quan hệ `chair left_of lamp` và manh mối “có người đứng gần ghế”. Có thể sửa từng điều kiện trước khi tìm.

Để chạy cùng câu với hai ngưỡng khoảng cách, dùng lệnh sau.

```powershell
$query = "Tìm ảnh ghế nằm bên trái đèn sau khi có người đứng gần ghế lúc 12h"
foreach ($gap in 40, 30) {
    $body = @{ text = $query; max_gap = $gap } | ConvertTo-Json
    $result = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9672/api/search -ContentType "application/json; charset=utf-8" -Body $body
    $first = $result.results[0]
    Write-Output "$gap  $($result.matches)  $($first.image.filename)  $($first.temporal_evidence.filename)"
}
```

| Chênh lệch tối đa | Số ảnh thỏa điều kiện | Ảnh đầu tiên | Ảnh manh mối |
| ---: | ---: | --- | --- |
| 40 | 165 | 12_635.jpg | 12_595.jpg |
| 30 | 162 | 12_975.jpg | 12_963.jpg |

Ở lần đầu, 635 − 595 = 40. Khi hạ ngưỡng xuống 30, cặp này bị loại. Ảnh `12_635.jpg` vẫn ở hạng 3 vì có thể ghép với `12_625.jpg`. Chênh lệch tính bằng chỉ số trong tên ảnh. Giao diện mặc định chỉ hiện 24 kết quả.

Bộ tách câu hỗ trợ tối đa một quan hệ và một manh mối. Với nhãn ngoài từ điển tiếng Việt, nhập tên tiếng Anh ở biểu mẫu. OWLv2 lấy tối đa 4.000 vùng cho mỗi tên và giữ tối đa 8 vùng mỗi tên trên một ảnh. Hai khung chỉ là dự đoán của mô hình.

## Chạy kiểm thử và đo kết quả

Các kiểm thử dùng phản hồi WISE và DRES giả lập, có thể chạy trên CPU.

```powershell
python -m pip install -r requirements.txt openpyxl
python -m unittest discover -s tests -v
```

Để đo trên dữ liệu thật, chạy cả hai dịch vụ và dùng bảng câu hỏi được cấp cho lớp. Cập nhật đường dẫn tệp Excel theo vị trí trên máy.

```powershell
$workbook = (Get-ChildItem "$HOME/Downloads/Query*thi*.xlsx" | Select-Object -First 1).FullName
python prepare_kis.py "$workbook" "$env:CASTLE_IMAGES" cases.json
python evaluate.py cases.json --k 24 --output results.json
```

Nếu dữ liệu WISE nằm ngoài `runtime/projects`, thêm `--db "đường-dẫn/castle5000/metadata/internal.db"` vào lệnh đánh giá. Khi đọc 16 câu chính từ trang KIS, chương trình bỏ các đáp án lặp trong từng câu và hai ảnh thiếu. Còn 111 cặp câu hỏi và ảnh đúng. Hai cách tìm đều dùng SigLIP2 với nguyên văn câu hỏi (`parse_text=false`). Trong [kết quả chạy lại](benchmark-kis-at24.json), cả hai tìm được ít nhất một đáp án cho 5/16 câu trong 24 ảnh đầu.

Các chỉ số lấy trung bình theo câu. AP@K chia cho giá trị nhỏ hơn giữa K và số ảnh đúng. nDCG dùng nhãn nhị phân. Để đo thêm quan hệ, có thể cung cấp `temporal_evidence` (tên ảnh đích và danh sách ảnh manh mối) hoặc `spatial_evidence` (tên ảnh đích và các cặp `subject`, `object` theo dạng [x, y, w, h] chuẩn hóa). Mỗi khung trong cặp cần có IoU từ 0,5 với nhãn tương ứng. Bộ KIS đang dùng chưa có các nhãn này.

## Điểm thi và kết nối DRES

Lệnh dưới đây đọc các cột `team`, `task`, `group`, `score` của tệp thi. Mỗi câu có cùng trọng số, kể cả câu 0 điểm. Tệp này do môn học cung cấp riêng. Điểm thi gồm cả 16 câu KIS và 6 câu QA, khác với phép đo trên danh sách ảnh ở trên.

```powershell
python contest_scores.py "$HOME/Downloads/scores-Thi Chinh Thuc (1).csv"
```

Kết nối DRES là tùy chọn, mặc định tắt. Theo mục 4–8 của hướng dẫn DRES Castle5000 của lớp, lấy mã phiên và mã buổi thi do ban tổ chức cấp. Đặt `DRES_SESSION` và `DRES_EVALUATION_ID` trong môi trường cục bộ rồi chạy `docker compose up -d --no-deps advanced`. Giữ kín mã phiên. Tệp `.env` nằm ngoài Git và ngữ cảnh dựng Docker.

Chọn **Cập nhật đề DRES** để đọc câu hiện tại. Với KIS, chọn **Gửi ảnh lên DRES** dưới ảnh cần nộp. Ứng dụng đổi `08_102.jpg` thành `day1_Kitchen_08_102` thuộc bộ `castle5000`. Với QA, nhập câu trả lời bằng chữ. Sau khi xác nhận, ứng dụng kiểm tra lại câu hiện tại trước khi gửi. Chỉ xác nhận khi có ý định nộp thật. Chức năng này đã được kiểm thử với phản hồi giả lập. Các lệnh tìm ảnh và đánh giá không nộp bài lên DRES.
