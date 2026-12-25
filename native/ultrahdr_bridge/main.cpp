#include "ultrahdr_api.h"

#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string>
#include <system_error>
#include <vector>

#if defined(_WIN32)
#include <fcntl.h>
#include <io.h>
#endif

namespace fs = std::filesystem;

namespace {

constexpr std::uint64_t kMaxPixels = 100000000ULL;
constexpr std::uint64_t kBytesPerPixelRgbaHalf = 8ULL;
constexpr std::uint64_t kMaxSdrBytes = 512ULL * 1024ULL * 1024ULL;

struct Args {
  fs::path base_jpeg;
  fs::path hdr_raw;
  fs::path output;
  unsigned int width = 0;
  unsigned int height = 0;
  uhdr_color_gamut_t gamut = UHDR_CG_UNSPECIFIED;
  float headroom = 0.0f;
};

std::string ValueAfter(int& i, int argc, char** argv, const char* option) {
  if (i + 1 >= argc) {
    throw std::invalid_argument(std::string("Missing value for ") + option);
  }
  return argv[++i];
}

unsigned int ParseDimension(const std::string& value, const char* name) {
  unsigned int parsed = 0;
  const char* begin = value.data();
  const char* end = begin + value.size();
  const auto result = std::from_chars(begin, end, parsed);
  if (result.ec != std::errc{} || result.ptr != end || parsed == 0) {
    throw std::invalid_argument(std::string("Invalid ") + name);
  }
  return parsed;
}

float ParseHeadroom(const std::string& value) {
  std::size_t consumed = 0;
  const float parsed = std::stof(value, &consumed);
  if (consumed != value.size() || !std::isfinite(parsed) || parsed <= 1.0f ||
      parsed >= (10000.0f / 203.0f)) {
    throw std::invalid_argument(
        "Headroom must be finite and in the supported range (1, 10000/203)");
  }
  return parsed;
}

Args ParseArgs(int argc, char** argv) {
  if (argc == 2 && std::string(argv[1]) == "--version") {
    std::cout << "Live2Motion Ultra HDR bridge; libultrahdr="
              << UHDR_LIB_VERSION_STR
              << "; pipeline=API-3; metadata=ISO21496-1+XMP\n";
    std::exit(0);
  }

  Args args;
  bool have_base = false;
  bool have_hdr = false;
  bool have_output = false;
  bool have_width = false;
  bool have_height = false;
  bool have_gamut = false;
  bool have_headroom = false;

  for (int i = 1; i < argc; ++i) {
    const std::string option(argv[i]);
    if (option == "--base") {
      args.base_jpeg = ValueAfter(i, argc, argv, "--base");
      have_base = true;
    } else if (option == "--hdr-raw") {
      args.hdr_raw = ValueAfter(i, argc, argv, "--hdr-raw");
      have_hdr = true;
    } else if (option == "--output") {
      args.output = ValueAfter(i, argc, argv, "--output");
      have_output = true;
    } else if (option == "--width") {
      args.width = ParseDimension(ValueAfter(i, argc, argv, "--width"), "width");
      have_width = true;
    } else if (option == "--height") {
      args.height = ParseDimension(ValueAfter(i, argc, argv, "--height"), "height");
      have_height = true;
    } else if (option == "--headroom") {
      args.headroom = ParseHeadroom(ValueAfter(i, argc, argv, "--headroom"));
      have_headroom = true;
    } else if (option == "--gamut") {
      const std::string gamut = ValueAfter(i, argc, argv, "--gamut");
      if (gamut == "DISPLAY_P3") {
        args.gamut = UHDR_CG_DISPLAY_P3;
      } else if (gamut == "BT_709") {
        args.gamut = UHDR_CG_BT_709;
      } else {
        throw std::invalid_argument("Unsupported color gamut: " + gamut);
      }
      have_gamut = true;
    } else {
      throw std::invalid_argument("Unknown argument: " + option);
    }
  }

  if (!(have_base && have_hdr && have_output && have_width && have_height &&
        have_gamut && have_headroom)) {
    throw std::invalid_argument(
        "Required: --base JPEG --hdr-raw RGBA16F|- --width N --height N "
        "--gamut DISPLAY_P3|BT_709 --headroom N --output JPEG");
  }

  const std::uint64_t pixels =
      static_cast<std::uint64_t>(args.width) * static_cast<std::uint64_t>(args.height);
  if (pixels == 0 || pixels > kMaxPixels) {
    throw std::invalid_argument("Image dimensions are outside the supported pixel limit");
  }
  if (pixels > std::numeric_limits<std::uint64_t>::max() / kBytesPerPixelRgbaHalf) {
    throw std::invalid_argument("Raw image byte size overflow");
  }
  if (args.base_jpeg.empty() || args.hdr_raw.empty() || args.output.empty()) {
    throw std::invalid_argument("Input and output paths cannot be empty");
  }
  return args;
}

std::vector<std::uint8_t> ReadBytes(const fs::path& path, std::uint64_t max_bytes) {
  std::error_code ec;
  const auto size = fs::file_size(path, ec);
  if (ec) {
    throw std::runtime_error("Cannot read input file size: " + path.string());
  }
  if (size == 0 || size > max_bytes ||
      size > static_cast<std::uint64_t>(std::numeric_limits<std::size_t>::max())) {
    throw std::runtime_error("Input file is empty or exceeds the configured size limit: " +
                             path.string());
  }
  std::vector<std::uint8_t> data(static_cast<std::size_t>(size));
  std::ifstream stream(path, std::ios::binary);
  if (!stream || !stream.read(reinterpret_cast<char*>(data.data()),
                              static_cast<std::streamsize>(data.size()))) {
    throw std::runtime_error("Could not read input file: " + path.string());
  }
  return data;
}

// Reads the half-float pixels from a file, or from standard input when path is "-".
std::unique_ptr<std::uint16_t[]> ReadHalfFloatPixels(const fs::path& path,
                                                     std::uint64_t expected_bytes) {
  const bool from_stdin = path == "-";
  std::ifstream file;
  if (from_stdin) {
#if defined(_WIN32)
    if (_setmode(_fileno(stdin), _O_BINARY) == -1) {
      throw std::runtime_error("Could not switch standard input to binary mode");
    }
#endif
  } else {
    file.open(path, std::ios::binary);
    if (!file) {
      throw std::runtime_error("Could not open input file: " + path.string());
    }
  }

  // Default-initialised on purpose: every byte is overwritten by the read.
  const auto size = static_cast<std::size_t>(expected_bytes);
  std::unique_ptr<std::uint16_t[]> pixels(new std::uint16_t[size / sizeof(std::uint16_t)]);
  auto* bytes = reinterpret_cast<char*>(pixels.get());
  bool exact = false;
  if (from_stdin) {
    exact = std::fread(bytes, 1, size, stdin) == size && std::fgetc(stdin) == EOF;
  } else {
    exact = file.read(bytes, static_cast<std::streamsize>(size)) &&
            file.peek() == std::ifstream::traits_type::eof();
  }
  if (!exact) {
    throw std::runtime_error(
        "RGBA half-float input size does not match width × height × 8 bytes");
  }
  return pixels;
}

void Check(const char* operation, const uhdr_error_info_t& status) {
  if (status.error_code == UHDR_CODEC_OK) {
    return;
  }
  std::string message(operation);
  message += " failed (libultrahdr error ";
  message += std::to_string(static_cast<int>(status.error_code));
  message += ")";
  if (status.has_detail && status.detail[0] != '\0') {
    message += ": ";
    message += status.detail;
  }
  throw std::runtime_error(message);
}

void WriteAtomically(const fs::path& destination,
                     const std::uint8_t* data,
                     std::size_t size) {
  if (fs::exists(destination)) {
    throw std::runtime_error("Refusing to overwrite existing Ultra HDR output: " +
                             destination.string());
  }
  if (!destination.parent_path().empty()) {
    fs::create_directories(destination.parent_path());
  }
  fs::path temporary = destination;
  temporary += ".part";

  try {
    {
      std::ofstream stream(temporary, std::ios::binary | std::ios::trunc);
      if (!stream || !stream.write(reinterpret_cast<const char*>(data),
                                   static_cast<std::streamsize>(size))) {
        throw std::runtime_error("Failed writing temporary Ultra HDR output");
      }
      stream.flush();
      if (!stream) {
        throw std::runtime_error("Failed flushing temporary Ultra HDR output");
      }
    }
    std::error_code ec;
    fs::rename(temporary, destination, ec);
    if (ec) {
      throw std::runtime_error("Could not publish Ultra HDR output: " + ec.message());
    }
  } catch (...) {
    std::error_code ignored;
    fs::remove(temporary, ignored);
    throw;
  }
}

void Encode(const Args& args) {
#if defined(_WIN32)
  static_assert(sizeof(void*) == 8, "The Live2Motion HDR bridge requires x64 Windows");
#endif
  const std::uint64_t pixel_count =
      static_cast<std::uint64_t>(args.width) * static_cast<std::uint64_t>(args.height);
  const std::uint64_t expected_raw_bytes = pixel_count * kBytesPerPixelRgbaHalf;

  auto base_bytes = ReadBytes(args.base_jpeg, kMaxSdrBytes);
  if (base_bytes.size() < 4 || base_bytes[0] != 0xFF || base_bytes[1] != 0xD8) {
    throw std::runtime_error("SDR base input is not a JPEG");
  }

  // Windows x64 is little-endian, so the input's binary16 channel layout is read
  // straight into the pixel buffer. A second copy would cost 8 bytes per pixel.
  const auto hdr_pixels = ReadHalfFloatPixels(args.hdr_raw, expected_raw_bytes);
  if (fs::exists(args.output)) {
    throw std::runtime_error("Refusing to overwrite existing Ultra HDR output: " +
                             args.output.string());
  }

  uhdr_raw_image_t hdr_image{};
  hdr_image.fmt = UHDR_IMG_FMT_64bppRGBAHalfFloat;
  hdr_image.cg = args.gamut;
  hdr_image.ct = UHDR_CT_LINEAR;
  hdr_image.range = UHDR_CR_FULL_RANGE;
  hdr_image.w = args.width;
  hdr_image.h = args.height;
  hdr_image.planes[UHDR_PLANE_PACKED] = hdr_pixels.get();
  hdr_image.stride[UHDR_PLANE_PACKED] = args.width;

  uhdr_compressed_image_t sdr_image{};
  sdr_image.data = base_bytes.data();
  sdr_image.data_sz = base_bytes.size();
  sdr_image.capacity = base_bytes.size();
  sdr_image.cg = args.gamut;
  sdr_image.ct = UHDR_CT_SRGB;
  sdr_image.range = UHDR_CR_FULL_RANGE;

  uhdr_codec_private_t* encoder = uhdr_create_encoder();
  if (encoder == nullptr) {
    throw std::runtime_error("libultrahdr could not allocate an encoder");
  }

  try {
    Check("register HDR raw image",
          uhdr_enc_set_raw_image(encoder, &hdr_image, UHDR_HDR_IMG));
    Check("register compressed SDR base",
          uhdr_enc_set_compressed_image(encoder, &sdr_image, UHDR_SDR_IMG));
    Check("set JPEG output",
          uhdr_enc_set_output_format(encoder, UHDR_CODEC_JPG));
    Check("set gain-map range",
          uhdr_enc_set_min_max_content_boost(encoder, 1.0f, args.headroom));
    Check("set target display peak brightness",
          uhdr_enc_set_target_display_peak_brightness(
              encoder, 203.0f * args.headroom));
    Check("set gain-map gamma",
          uhdr_enc_set_gainmap_gamma(encoder, 1.0f));
    Check("set single-channel gain map",
          uhdr_enc_set_using_multi_channel_gainmap(encoder, 0));
    Check("set gain-map quality",
          uhdr_enc_set_quality(encoder, 95, UHDR_GAIN_MAP_IMG));
    Check("set best-quality preset",
          uhdr_enc_set_preset(encoder, UHDR_USAGE_BEST_QUALITY));
    Check("encode Ultra HDR JPEG", uhdr_encode(encoder));

    uhdr_compressed_image_t* encoded = uhdr_get_encoded_stream(encoder);
    if (encoded == nullptr || encoded->data == nullptr || encoded->data_sz < 1024) {
      throw std::runtime_error("libultrahdr returned an empty or invalid encoded stream");
    }
    if (encoded->data_sz > static_cast<std::size_t>(std::numeric_limits<int>::max())) {
      throw std::runtime_error("Encoded Ultra HDR JPEG exceeds validator size limits");
    }
    const auto* output_data = static_cast<const std::uint8_t*>(encoded->data);
    if (output_data[0] != 0xFF || output_data[1] != 0xD8) {
      throw std::runtime_error("libultrahdr output is not a JPEG stream");
    }
    if (!is_uhdr_image(encoded->data, static_cast<int>(encoded->data_sz))) {
      throw std::runtime_error(
          "libultrahdr output failed its independent Ultra HDR structure validator");
    }

    WriteAtomically(args.output, output_data, encoded->data_sz);
    std::cout << "OK libultrahdr=" << UHDR_LIB_VERSION_STR
              << " bytes=" << encoded->data_sz
              << " width=" << args.width
              << " height=" << args.height << "\n";
  } catch (...) {
    uhdr_release_encoder(encoder);
    throw;
  }
  uhdr_release_encoder(encoder);
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Args args = ParseArgs(argc, argv);
    Encode(args);
    return 0;
  } catch (const std::exception& exc) {
    std::cerr << "ERROR " << exc.what() << "\n";
    return 2;
  }
}
