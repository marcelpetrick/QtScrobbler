foreach(name IN ITEMS parse_log common cli gui conf dbcache parse_ipod submit gettrackinfo scrobble)
    add_executable(test_${name} test_${name}.cpp)
    target_link_libraries(test_${name} PRIVATE scrobble Qt6::Test)
    target_compile_definitions(test_${name} PRIVATE
        EXAMPLE_LOG="${PROJECT_SOURCE_DIR}/examples/scrobble.log"
        CLI_BINARY="$<TARGET_FILE:scrobbler>"
    )
    add_test(NAME ${name} COMMAND test_${name})
    set_tests_properties(${name} PROPERTIES
        TIMEOUT 20
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen;TZ=UTC"
    )
endforeach()
add_dependencies(test_cli scrobbler)
target_link_libraries(test_gui PRIVATE scrobble_gui)
target_sources(test_gui PRIVATE "${QTSCROBBLER_RESOURCE_FILE}")
add_dependencies(test_gui translations_qm)

if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_compile_definitions(test_parse_ipod PRIVATE QTSCROBBLER_TEST_ZLIB_INIT_FAILURE)
    target_link_libraries(test_parse_ipod PRIVATE ZLIB::ZLIB)
    target_link_options(test_parse_ipod PRIVATE "LINKER:--wrap=inflateInit_")
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
add_test(NAME pipeline_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_pipeline.py")
# Each simulated pipeline has its own deadline. Allow time for the full suite
# when subprocess startup competes with the instrumented CTests.
set_tests_properties(pipeline_contract PROPERTIES TIMEOUT 90)

if(HAVE_LIBMTP)
    add_executable(test_parse_mtp test_parse_mtp.cpp)
    target_link_libraries(test_parse_mtp PRIVATE scrobble Qt6::Test PkgConfig::LIBMTP)
    add_test(NAME parse_mtp COMMAND test_parse_mtp)
    set_tests_properties(parse_mtp PROPERTIES TIMEOUT 20 ENVIRONMENT "TZ=UTC;QT_QPA_PLATFORM=offscreen")
endif()

if(HAVE_LIBMTP AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    # Keep the GUI integration test on its real parser path without accessing USB.
    target_compile_definitions(test_gui PRIVATE QTSCROBBLER_GUI_FAKE_MTP)
    target_link_libraries(test_gui PRIVATE PkgConfig::LIBMTP)
    foreach(symbol IN ITEMS LIBMTP_Init LIBMTP_Get_Connected_Devices LIBMTP_Release_Device_List
            LIBMTP_Get_Friendlyname LIBMTP_Get_Tracklisting_With_Callback LIBMTP_Get_Errorstack
            LIBMTP_Clear_Errorstack LIBMTP_destroy_track_t LIBMTP_Update_Track_Metadata)
        target_link_options(test_gui PRIVATE "LINKER:--wrap=${symbol}")
    endforeach()
endif()

target_include_directories(test_gui PRIVATE "${PROJECT_BINARY_DIR}/src/qt/scrobble_gui_autogen/include")
target_compile_definitions(test_gui PRIVATE GUI_BINARY="$<TARGET_FILE:qtscrob>")
add_dependencies(test_gui qtscrob)
add_executable(test_translations test_translations.cpp)
target_link_libraries(test_translations PRIVATE scrobble_gui Qt6::Test)
target_sources(test_translations PRIVATE "${QTSCROBBLER_RESOURCE_FILE}")
target_include_directories(test_translations PRIVATE "${PROJECT_BINARY_DIR}/src/qt/scrobble_gui_autogen/include")
target_compile_definitions(test_translations PRIVATE TRANSLATION_SOURCE_DIR="${PROJECT_SOURCE_DIR}/src/language")
add_dependencies(test_translations translations_qm)
add_test(NAME translations COMMAND test_translations)
set_tests_properties(translations PROPERTIES TIMEOUT 20 ENVIRONMENT "QT_QPA_PLATFORM=offscreen;TZ=UTC")
add_test(NAME gui_process COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_gui_process.py" "$<TARGET_FILE:qtscrob>")
set_tests_properties(gui_process PROPERTIES TIMEOUT 40)
add_test(NAME zlib_installer_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_install_zlib.py")
set_tests_properties(zlib_installer_contract PROPERTIES TIMEOUT 30)
add_test(NAME coverage_accounting COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_coverage_tools.py")
set_tests_properties(coverage_accounting PROPERTIES TIMEOUT 20)
add_test(NAME mutation_accounting COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mutation_score.py")
set_tests_properties(mutation_accounting PROPERTIES TIMEOUT 20)
add_test(NAME quality_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_quality_checks.py")
set_tests_properties(quality_contract PROPERTIES TIMEOUT 30)

add_test(NAME mutation_installer_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mutation_installer.py")
set_tests_properties(mutation_installer_contract PROPERTIES TIMEOUT 30)
add_test(NAME mutation_coverage_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mutation_coverage.py")
set_tests_properties(mutation_coverage_contract PROPERTIES TIMEOUT 20)

# Acceptance workflows use real production code; process E2E cases launch binaries.
set_tests_properties(cli PROPERTIES LABELS "acceptance;e2e")
set_tests_properties(gui scrobble translations PROPERTIES LABELS "acceptance;integration")
set_tests_properties(gui_process PROPERTIES LABELS "acceptance;e2e;smoke")

add_test(NAME mutation_toolchain_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mutation_toolchain.py")
set_tests_properties(mutation_toolchain_contract PROPERTIES TIMEOUT 30)
add_test(NAME mull_callfix_installer_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mull_callfix_installer.py")
set_tests_properties(mull_callfix_installer_contract PROPERTIES TIMEOUT 30)
add_test(NAME mutation_toolchain_evidence_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mutation_toolchain_evidence.py")
set_tests_properties(mutation_toolchain_evidence_contract PROPERTIES TIMEOUT 30)

add_test(NAME aux_tools_installer_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_aux_tools_installer.py")
set_tests_properties(aux_tools_installer_contract PROPERTIES TIMEOUT 30)

add_test(NAME offline_runner_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_offline_runner.py")
set_tests_properties(offline_runner_contract PROPERTIES TIMEOUT 30)

add_test(NAME mutation_campaign_selection_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_mutation_campaign_selection.py")
set_tests_properties(mutation_campaign_selection_contract PROPERTIES TIMEOUT 30)

add_test(NAME release_notes_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_release_notes.py")
set_tests_properties(release_notes_contract PROPERTIES TIMEOUT 30)

add_test(NAME release_workflow_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_release_workflow.py")
set_tests_properties(release_workflow_contract PROPERTIES TIMEOUT 30)

add_test(NAME qt_sdk_windows_installer_contract COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/test_qt_sdk_windows_installer.py")
set_tests_properties(qt_sdk_windows_installer_contract PROPERTIES TIMEOUT 30)
