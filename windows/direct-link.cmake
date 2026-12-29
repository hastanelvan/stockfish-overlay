# Project-local rules for the pinned x64 NMake generator. Use the MSVC linker's
# integrated manifest support, including in CMake's compiler and feature tests.
# OpenCV and its Python module have no custom Windows manifest input.
if(MSVC AND CMAKE_GENERATOR STREQUAL "NMake Makefiles")
  foreach(lang IN ITEMS C CXX)
    foreach(kind IN ITEMS LINK_EXECUTABLE CREATE_SHARED_LIBRARY CREATE_SHARED_MODULE)
      set(rule "CMAKE_${lang}_${kind}")
      if(DEFINED ${rule} AND "${${rule}}" MATCHES "vs_link_")
        string(REGEX REPLACE "^.*<CMAKE_LINKER>" "<CMAKE_LINKER> /MANIFEST:EMBED" ${rule} "${${rule}}")
      endif()
    endforeach()
  endforeach()
endif()
