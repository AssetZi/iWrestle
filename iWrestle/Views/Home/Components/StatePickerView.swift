//
//  StatePickerView.swift
//  iWrestle
//
//  "Your state" sheet for families who keep location off. Picking a state
//  saves it on LocationManager; HomeView reloads when it changes.
//

import SwiftUI

struct StatePickerView: View {
    @Environment(LocationManager.self) var lm
    @Environment(\.dismiss) var dismiss

    var body: some View {
        VStack(spacing: 0) {
            DragHandle()

            Text("Your state")
                .font(.sheetTitle)
                .tracked(-0.01, 17)
                .foregroundStyle(Theme.textPrimary)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, Theme.gutter)
                .padding(.top, 16)
                .padding(.bottom, 8)
                .accessibilityAddTraits(.isHeader)

            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(USState.all) { state in
                            row(state)
                        }
                    }
                    .padding(.bottom, 12)
                }
                .onAppear {
                    if let current = lm.chosenState {
                        proxy.scrollTo(current.id, anchor: .center)
                    }
                }
            }
        }
        .background(Theme.slate900)
        .presentationDetents([.large])
        .presentationDragIndicator(.hidden)
        .presentationBackground(Theme.slate900)
        .presentationCornerRadius(Theme.Radius.sheet)
    }

    private func row(_ state: USState) -> some View {
        let selected = state == lm.chosenState
        return Button {
            lm.chosenState = state
            dismiss()
        } label: {
            HStack {
                Text(state.name)
                    .font(.row)
                    .foregroundStyle(Theme.textPrimary)
                Spacer()
                if selected {
                    LucideIcon(.check, size: 16, strokeWidth: 2)
                        .foregroundStyle(Theme.gold)
                }
            }
            .padding(.horizontal, Theme.gutter)
            .padding(.vertical, 13)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(Theme.borderSubtle)
                .frame(height: 1)
                .padding(.leading, Theme.gutter)
        }
        .accessibilityAddTraits(selected ? .isSelected : [])
        .id(state.id)
    }
}
