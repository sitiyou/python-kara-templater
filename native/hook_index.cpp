// Build the seekable per-tile draw lists from already lowered drawing
// intervals.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace {
using Record = std::vector<float>;
class Records {
public:
  const size_t base;
  Record data;
  explicit Records(size_t offset) : base(offset) {}
  int add(const Record &record) {
    std::string key(reinterpret_cast<const char *>(record.data()),
                    record.size() * sizeof(float));
    auto found = offsets.find(key);
    if (found != offsets.end())
      return found->second;
    size_t pos = base + data.size();
    if (pos >= (1u << 24) - 4) {
      while (pos % 4) {
        data.push_back(0);
        ++pos;
      }
    }
    if (pos + record.size() > 2048u * 8192 * 4)
      throw std::length_error(
          "hook data texture is full; export a shorter interval");
    data.insert(data.end(), record.begin(), record.end());
    offsets.emplace(std::move(key), static_cast<int>(pos));
    return static_cast<int>(pos);
  }

private:
  std::unordered_map<std::string, int> offsets;
};
struct Event {
  double time;
  int order, record, planes;
};
struct Work {
  int64_t delta = 0;
  int tile = -1, count = 0, owner = -1;
};
long integer(PyObject *o) {
  long n = PyLong_AsLong(o);
  if (PyErr_Occurred())
    throw std::invalid_argument("invalid tile index");
  return n;
}
PyObject *tuple_item(PyObject *o, int i, int size) {
  if (!PyTuple_Check(o) || PyTuple_GET_SIZE(o) != size)
    throw std::invalid_argument("invalid tile span");
  return PyTuple_GET_ITEM(o, i);
}
template <class T> T read_field(const char *&pos, const char *end) {
  if (static_cast<size_t>(end - pos) < sizeof(T))
    throw std::invalid_argument("truncated tile span");
  T value;
  std::memcpy(&value, pos, sizeof(T));
  pos += sizeof(T);
  return value;
}
} // namespace

PyObject *hook_tile_index(PyObject *, PyObject *args) {
  int width, height, tile_size, max_tile, base;
  long long budget;
  double start, stop;
  PyObject *groups;
  if (!PyArg_ParseTuple(args, "O!iiiiiLdd", &PyList_Type, &groups, &width,
                        &height, &tile_size, &base, &max_tile, &budget, &start,
                        &stop))
    return nullptr;
  if (width <= 0 || height <= 0 || tile_size <= 0 || base < 0) {
    PyErr_SetString(PyExc_ValueError,
                    "invalid scene dimensions or data offset");
    return nullptr;
  }
  try {
    const int cols = (width - 1) / tile_size + 1,
              rows = (height - 1) / tile_size + 1;
    std::vector<std::vector<Event>> tiles(static_cast<size_t>(cols) * rows);
    for (Py_ssize_t g = 0; g < PyList_GET_SIZE(groups); ++g) {
      PyObject *group = PyList_GET_ITEM(groups, g);
      const long relocation = integer(tuple_item(group, 0, 2));
      PyObject *spans = tuple_item(group, 1, 2);
      if (!PyBytes_Check(spans))
        throw std::invalid_argument("invalid tile span group");
      const char *pos = PyBytes_AS_STRING(spans);
      const char *end = pos + PyBytes_GET_SIZE(spans);
      while (pos != end) {
        const double lo = read_field<double>(pos, end);
        const double hi = read_field<double>(pos, end);
        const int order = read_field<int32_t>(pos, end);
        const auto draws = read_field<uint32_t>(pos, end);
        if (!std::isfinite(lo) || !std::isfinite(hi) || lo >= hi)
          throw std::invalid_argument("invalid tile interval");
        for (uint32_t j = 0; j < draws; ++j) {
          int tile = read_field<int32_t>(pos, end);
          int record = read_field<int32_t>(pos, end);
          int planes = read_field<int32_t>(pos, end);
          if (tile < 0 || static_cast<size_t>(tile) >= tiles.size())
            throw std::invalid_argument("tile outside grid");
          auto &events = tiles[tile];
          events.push_back(
              {lo, order, static_cast<int>(relocation + record), planes});
          if (hi < stop)
            events.push_back({hi, order, -1, 0});
        }
      }
    }
    Records records(base);
    Record directory(tiles.size(), -1);
    std::map<double, Work> work;
    for (size_t tile = 0; tile < tiles.size(); ++tile) {
      auto &events = tiles[tile];
      if (events.empty())
        continue;
      std::sort(events.begin(), events.end(),
                [](const Event &a, const Event &b) {
                  if (a.time != b.time)
                    return a.time < b.time;
                  // Release the old command before acquiring its replacement.
                  return a.record < b.record;
                });
      std::map<int, Event> active;
      Record track{0, static_cast<float>(start), -1}, commands;
      int count = 0;
      const int area =
          std::min(tile_size,
                   width - static_cast<int>(tile % cols) * tile_size) *
          std::min(tile_size,
                   height - static_cast<int>(tile / cols) * tile_size);
      for (size_t i = 0; i < events.size();) {
        double time = events[i].time;
        int previous = count;
        do {
          const auto &event = events[i++];
          auto it = active.find(event.order);
          if (it != active.end()) {
            count -= it->second.planes;
            active.erase(it);
          }
          if (event.record >= 0) {
            active.emplace(event.order, event);
            count += event.planes;
          }
        } while (i < events.size() && events[i].time == time);
        auto &step = work[time];
        step.delta += static_cast<int64_t>(count - previous) * area;
        if (count > max_tile && step.tile < 0) {
          step.tile = static_cast<int>(tile);
          step.count = count;
          step.owner =
              std::max_element(active.begin(), active.end(),
                               [](const auto &a, const auto &b) {
                                 return a.second.planes < b.second.planes;
                               })
                  ->first;
        }
        commands.clear();
        commands.push_back(static_cast<float>(active.size()));
        for (const auto &entry : active)
          commands.push_back(static_cast<float>(entry.second.record));
        const int ref = active.empty() ? -1 : records.add(commands);
        if (time == start)
          track.back() = static_cast<float>(ref);
        else if (ref != track.back()) {
          track.push_back(static_cast<float>(time));
          track.push_back(static_cast<float>(ref));
        }
      }
      if (track.size() > 3 || track.back() >= 0) {
        track[0] = static_cast<float>((track.size() - 1) / 2);
        directory[tile] = static_cast<float>(records.add(track));
      }
    }
    int64_t total = 0;
    for (const auto &[time, step] : work) {
      total += step.delta;
      if (step.tile >= 0 || total > budget)
        return Py_BuildValue(
            "y#i(diiL)", "", Py_ssize_t(0), -1, time, step.tile, step.owner,
            static_cast<long long>(step.tile >= 0 ? step.count : total));
    }
    int root = records.add(directory);
    return Py_BuildValue(
        "y#iO", reinterpret_cast<const char *>(records.data.data()),
        static_cast<Py_ssize_t>(records.data.size() * sizeof(float)), root,
        Py_None);
  } catch (const std::bad_alloc &) {
    return PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError, e.what());
    return nullptr;
  }
}
